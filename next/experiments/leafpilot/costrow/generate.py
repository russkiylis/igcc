#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate a checked first-pass cost table for two x86 move instructions."""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = spec_from_file_location("costrow_constraints", HERE.parent / "iramove/generate.py")
moves = module_from_spec(spec)
spec.loader.exec_module(moves)
MODES = moves.MODES
PINS = {
    **moves.PINS,
    "ira-costs.cc": "234e7f97ab15dbf8725e453a58880b7377ee5c518fe77f2dbab71af5aac17333",
    "ira-int.h": "afbfec872426e7e0fbc2d352ac3ade7232cc72d886bcafb66d3def4532a88f48",
    "config/i386/i386.cc": "c1d105320bdbef68b11ceaa4875bf4d0c236817a85ba2114f3e7ead3c26e390e",
}
TOP = "static void\nrecord_reg_classes (int n_alts,"
LOOP = "  for (alt = 0; alt < n_alts; alt++)"
SPILL = "  if (allocno_p)\n    for (i = 0; i < n_ops; i++)"
QUERY = """igcc_move_costs (n_alts, n_ops, ops, modes, constraints, insn,
                       pref, preferred, insn_allows_mem)"""
SELECT = moves.SELECT.replace("iramove", "costrow").replace("IRAMOVE", "COSTROW")
PROBE = """static struct igcc_costrow_stats
{
  unsigned long long calls, hits, shape[4];
  ~igcc_costrow_stats ()
  {
    fprintf (stderr, "igcc-costrow-audit %llu %llu %llu %llu %llu %llu\\n",
             calls, hits, shape[0], shape[1], shape[2], shape[3]);
  }
} igcc_costrow_stats;
"""
BEFORE = """  ++igcc_costrow_stats.calls;
  int igcc_expected[2][N_REG_CLASSES + 1], igcc_mem[2];
  const int igcc_shape = @QUERY;
  if (igcc_shape)
    {
      ++igcc_costrow_stats.hits;
      ++igcc_costrow_stats.shape[igcc_shape - 1];
      for (int z = 0; z != 2; ++z)
        {
          igcc_mem[z] = insn_allows_mem[z];
          insn_allows_mem[z] = 0;
          if (REG_P (ops[z]) && REGNO (ops[z]) >= FIRST_PSEUDO_REGISTER)
            {
              size_t count = regno_cost_classes[REGNO (ops[z])]->num + 1;
              memcpy (igcc_expected[z], op_costs[z], sizeof (int) * count);
              memcpy (op_costs[z], init_cost, sizeof (int) * count);
            }
        }
    }
"""
AFTER = """  if (igcc_shape)
    for (int z = 0; z != 2; ++z)
      if (REG_P (ops[z]) && REGNO (ops[z]) >= FIRST_PSEUDO_REGISTER)
        {
          size_t count = regno_cost_classes[REGNO (ops[z])]->num + 1;
          if (igcc_mem[z] != insn_allows_mem[z]
              || memcmp (igcc_expected[z], op_costs[z], sizeof (int) * count))
            abort ();
        }
"""


def operand(spec):
    """Parse only symbols present in the two pinned descriptions."""
    cost, ignored, reg, mem = 0, False, "", ""
    while spec:
        symbol = spec[:2] if spec[0] in "YBj" else spec[0]
        spec = spec[len(symbol):]
        if ignored:
            if symbol not in ("y", "x", "k", "r", "m", "Yd"):
                raise ValueError("unknown ignored constraint")
            ignored = False
        elif symbol == "*":
            ignored = True
        elif symbol in ("?", "^"):
            cost += 2
        elif symbol in ("=", "i", "F", "Z", "e", "C", "BC"):
            continue  # Only plain register or memory operands are eligible.
        elif symbol == "g" and not (reg or mem):
            reg, mem = "R", "M"
        elif symbol in ("r", "v", "Yv", "jc") and not reg:
            reg = symbol.upper()
        elif symbol in ("o", "m", "Bk") and not mem:
            mem = "BK" if symbol == "Bk" else "M"
        else:
            raise ValueError(f"unexpected constraint {symbol}")
    if ignored or (mem and reg and (reg, mem) != ("R", "M")):
        raise ValueError("unexpected constraint form")
    role = reg + mem
    return {"": "NONE", "M": "MEM"}.get(role, role), cost


def groups(lhs, rhs):
    rows = {}
    for i, (a, b) in enumerate(zip(lhs.split(","), rhs.split(","), strict=True)):
        x, cx = operand(a)
        y, cy = operand(b)
        if x == "NONE":
            continue  # GCC leaves before considering the second operand.
        if y == "NONE":
            # A failed alternative can still record memory on the first operand.
            if x not in ("MEM", "RM"):
                continue
            cx = cy = 0
        if x not in ("R", "V", "MEM") or y not in ("R", "RM", "V", "BK", "NONE"):
            raise ValueError("unexpected operand combination")
        key = x, y, cx + cy
        rows[key] = rows.get(key, 0) | (1 << i)
    return rows


def helper(md):
    code = (HERE / "costs.inc").read_text()
    tables = []
    for mode in ("DI", "SI"):
        a, b = moves.constraints(md, mode)
        code = code.replace(f"@{mode}0", a).replace(f"@{mode}1", b)
        rows = groups(a, b)
        if rows["R", "RM", 0] != (9 if mode == "DI" else 1):
            raise ValueError("integer alternative mask changed")
        lines = [f"  {{0x{mask:x}, IGCC_{x}, IGCC_{y}, {cost}}},"
                 for (x, y, cost), mask in rows.items()]
        tables.append(f"static const igcc_move_entry igcc_{mode.lower()}_entries[] = {{\n"
                      + "\n".join(lines) + "\n};")
    return code.replace("@TABLES", "\n".join(tables))


def render(root, mode):
    path = root / "gcc/ira-costs.cc"
    if mode not in MODES or any(ord(c) < 32 or c in ('"', '\\') for c in str(path)):
        raise ValueError("bad mode or source path")
    files = {p: (root / "gcc" / p).read_bytes() for p in PINS}
    if {p: sha256(raw).hexdigest() for p, raw in files.items()} != PINS:
        raise ValueError("expected the pinned GCC 16.2 IRA and x86 constraints")
    text = files["ira-costs.cc"].decode()
    if mode != "base":
        start = text.index(TOP)
        stop = text.index("\n}", start)
        code = helper(files["config/i386/i386.md"].decode())
        points = [(text.index('#include "print-rtl.h"'), '#include "plugin.h"\n')]
        if mode == "audit":
            code += PROBE
            query = BEFORE.replace("@QUERY", QUERY)
            points.append((text.index(SPILL, start, stop), AFTER))
        else:
            condition = QUERY
            if mode == "paired":
                code += SELECT
                condition = "igcc_costrow_active && " + condition
            query = f"  if ({condition})\n    n_alts = 0;\n"
        points.append((text.index(LOOP, start, stop), query))
        points.append((text.rindex("/*", 0, start), code + "\n"))
        for pos, fragment in sorted(points, reverse=True):
            line = text[:pos].count("\n") + 1
            text = text[:pos] + fragment + f"#line {line}\n" + text[pos:]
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
