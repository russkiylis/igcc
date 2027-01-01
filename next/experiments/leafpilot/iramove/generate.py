#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Precompute exact IRA alternatives for ordinary x86 register and memory moves."""
from argparse import ArgumentParser
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
MODES = ("base", "trial", "paired", "audit")
SIZES = {"DI": 28, "SI": 18, "QI": 16}
PINS = {
    "ira.cc": "271379897cf1c35da2c391e32b859b785c62a12ecb1f48929a11752fa3cc7232",
    "recog.cc": "0ffc60369a39773d928014c1e738de033cc7a366fb86b97a48e12f748981ff73",
    "recog.h": "f95de8e612758e4e35aec029eed601d19fa484d7fa62ac4dea9788b36069e688",
    "lra-constraints.cc": "0ce4995c844588d76c784c23ea65c70d53115bc51639dec0e37568013d235dea",
    "common.md": "a9faf5745e9c90869844495f22f8314150792ad83006e939d2724b2c1c1cf0d5",
    "config/i386/i386.md": "afb58ee59590cfa67708ec046d34b04b70332db162e55f8ea9e286330d43aa3f",
    "config/i386/constraints.md": "dddc5eb7a550e5db9fc4350024877d9917728985697e17ed1f8059ef17dbebed",
    "config/i386/predicates.md": "5075f3aae42a16baab5e7e9c9fdab376b7cfcfea81f0f9ca53d55e1db9ecbf87",
    "genpreds.cc": "970886e58e931fcf7ddf4871d2c142966a654908b831518f41d31b1bc10011ac",
}
TOP = "alternative_mask\nira_setup_alts (rtx_insn *insn)\n{"
LOOP = "  for (nop = 0; nop < recog_data.n_operands; nop++)\n    if (recog_data.constraints[nop][0] == '%')"
RETURN = "  return exact_alts ? exact_alts : alts;"
QUERY = "igcc_move_exact_alts (insn) & preferred"
SELECT = """static const bool igcc_iramove_active = [] () {
  const char *p = getenv ("IGCC_TEST_IRAMOVE");
  if (!p)
    return false;
  if ((p[0] != '0' && p[0] != '1') || p[1])
    abort ();
  fprintf (stderr, "igcc-iramove-mode=%c\\n", p[0]);
  return p[0] == '1';
} ();
"""
PROBE = """static struct igcc_iramove_stats
{
  unsigned long long calls, hits, counts[3];
  ~igcc_iramove_stats ()
  {
    fprintf (stderr, "igcc-iramove-audit %llu %llu %llu %llu %llu\\n",
             calls, hits, counts[0], counts[1], counts[2]);
  }
} igcc_move_stats;
"""
VERIFY = """  ++igcc_move_stats.calls;
  if (igcc_move_mask)
    {
      if (igcc_move_mask != exact_alts || (igcc_move_mask & ~alts))
        abort ();
      ++igcc_move_stats.hits;
      unsigned shape = (recog_data.n_alternatives == 28 ? 0
                        : recog_data.n_alternatives == 18 ? 1 : 2);
      ++igcc_move_stats.counts[shape];
    }
"""


def constraints(md, mode):
    """Read the two operand constraints and remove genoutput's whitespace."""
    pattern = (r'\(define_insn "\*mov' + mode.lower() + r'_internal"\s+\[\(set '
               r'\(match_operand:' + mode + r' 0 "nonimmediate_operand"\s+"([^"]+)"\)'
               r'\s+\(match_operand:' + mode + r' 1 "general_operand"\s+"([^"]+)"\)\)\]')
    (pair,) = re.findall(pattern, md)
    a, b = (''.join(s.split()) for s in pair)
    if any(x.count(',') + 1 != SIZES[mode] or re.search(r'[%0-9#]', x) for x in (a, b)):
        raise ValueError("unexpected alternatives, ties or commutative input")
    return a, b


def operand(spec, register):
    """Return False, True, or a required target-dependent register class."""
    if not spec:
        raise ValueError("empty constraint")
    possible = set()
    while spec:
        token = spec[:2] if spec[0] == "B" else spec[0]
        spec = spec[len(token):]
        if token in ("*", "=", "F", "e", "n", "i", "Z", "C", "BC"):
            # Modifiers and immediate-only constraints never grant a REG/MEM match.
            continue
        if token == "g":
            possible.add(True)
        elif token in ("m", "o", "Bk"):
            # extract_mem_from_operand on a plain REG or MEM returns itself.
            if not register:
                possible.add(True)
        elif token in ("r", "R", "q", "Q"):
            if register:
                possible.add(True)
        elif token in ("v", "k", "y"):
            if register:
                possible.add(token)
        else:
            raise ValueError(f"unknown constraint {token}")
    if True in possible:
        return True
    if not possible:
        return False
    (required,) = possible
    return required


def groups(dst, src, reg_dst, reg_src):
    """Conjoin operands, then collect bits with the same runtime predicate."""
    grouped = defaultdict(list)
    for index, (x, y) in enumerate(zip(dst.split(","), src.split(","), strict=True)):
        if "?" in x + y:
            continue  # The nonnegative penalty prevents an exact match.
        conditions = {operand(x, reg_dst), operand(y, reg_src)}
        if False in conditions:
            continue
        conditions.discard(True)
        (key,) = conditions or {None}
        grouped[key].append(index)
    return dict(grouped)


def expression(dst, src, reg_dst, reg_src):
    terms = []
    for letter, indices in groups(dst, src, reg_dst, reg_src).items():
        bits = " | ".join(f"ALTERNATIVE_BIT ({n})" for n in indices)
        if letter:
            test = f"reg_class_for_constraint (CONSTRAINT_{letter}) != NO_REGS"
            bits = f"({test}\n                ? ({bits}) : 0)"
        terms.append(bits)
    if not terms:
        raise ValueError("empty exact mask")
    return " |\n              ".join(terms)


def function(md):
    cases = []
    for mode, n in SIZES.items():
        dst, src = constraints(md, mode)
        cases.append(f"""
    case {n}: /* mov{mode.lower()}_internal */
      if (strcmp (recog_data.constraints[0], "{dst}") != 0
          || strcmp (recog_data.constraints[1], "{src}") != 0)
        return 0;
      if (MEM_P (src))
        return {expression(dst, src, True, False)};
      if (MEM_P (dst))
        return {expression(dst, src, False, True)};
      return {expression(dst, src, True, True)};
""")
    return """/* Precomputed zero-penalty alternatives for REG/REG, REG/MEM and
   MEM/REG moves.  Match the actual constraints, never instruction numbers.
   Query register class availability under the current function's options.
   The caller intersects this mask with GCC's preferred alternatives and
   runs the original algorithm whenever the intersection is empty.  */
static inline alternative_mask
igcc_move_exact_alts (rtx_insn *insn)
{
#if defined (TARGET_MMX) && defined (TARGET_AVX512F) && defined (TARGET_SSE)
  if (CHECKING_P || flag_checking || INSN_CODE (insn) < 0
      || recog_data.n_operands != 2)
    return 0;
  rtx dst = recog_data.operand[0], src = recog_data.operand[1];
  if (!(REG_P (dst) && (REG_P (src) || MEM_P (src)))
      && !(MEM_P (dst) && REG_P (src)))
    return 0;
  switch (recog_data.n_alternatives)
    {""" + "".join(cases) + """    }
#endif
  return 0;
}
"""


def render(root, mode):
    path = root / "gcc/ira.cc"
    if mode not in MODES or any(ord(c) < 32 or c in ('"', '\\') for c in str(path)):
        raise ValueError("bad mode or source path")
    files = {p: (root / "gcc" / p).read_bytes() for p in PINS}
    if {p: sha256(raw).hexdigest() for p, raw in files.items()} != PINS:
        raise ValueError("expected the pinned GCC 16.2 IRA and x86 constraints")
    text = files["ira.cc"].decode()
    if mode != "base":
        start = text.index(TOP)
        stop = text.index("\n}", start)
        helper = function(files["config/i386/i386.md"].decode())
        query = QUERY
        if mode == "paired":
            helper += SELECT
            query = f"igcc_iramove_active ? ({query}) : 0"
        lead = f"  alternative_mask igcc_move_mask = {query};\n"
        points = []
        if mode == "audit":
            helper += PROBE
            points.append((text.index(RETURN, start, stop), VERIFY))
        else:
            lead += "  if (igcc_move_mask)\n    return igcc_move_mask;\n"
        points.append((text.index(LOOP, start, stop), lead))
        points.append((text.rindex("/*", 0, start), helper + "\n"))
        for position, code in sorted(points, reverse=True):
            line = text[:position].count("\n") + 1
            text = text[:position] + code + f"#line {line}\n" + text[position:]
    return f'#line 1 "{path}"\n' + text


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("destination", type=Path)
    cli.add_argument("mode", choices=MODES)
    args = cli.parse_args()
    root = args.root.resolve(strict=True)
    if args.destination.resolve().is_relative_to(root):
        cli.error("choose an output outside the GCC tree")
    result = render(root, args.mode)
    with args.destination.open("x") as stream:
        stream.write(result)
