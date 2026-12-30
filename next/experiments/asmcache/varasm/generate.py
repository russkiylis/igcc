#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Instrument a private copy of the unmodified GCC 16.2 gcc/varasm.cc."""
import argparse
from hashlib import sha256
from pathlib import Path

PIN = "14e84127bd18f6f31ec3d186a1eb7dfdb951e7c14c261156975290ece0cabb9e"
# Insert before these physical lines. No replacements of GCC statements.
# 1..4 reserve one number, including the single number for all four boundaries.
SITES = {
    2075: ("if (crtl->has_bb_partition)", "IGCC_VA (5, decl, const_labelno, 0);"),
    2085: ("const_labelno++;", "IGCC_VA (1, decl, const_labelno, 0);"),
    2265: ("}", "  IGCC_VA (6, decl, const_labelno, 0);"),
    2984: ("++const_labelno;", "IGCC_VA (2, NULL_TREE, const_labelno, 0);"),
    # Only after build_decl is the literal's own UID available.
    3739: ("DECL_ARTIFICIAL (decl) = 1;", "IGCC_VA (3, decl, labelno, TREE_CODE (exp));"),
    3871: ("if (flag_syntax_only)",
           "IGCC_VA (7, GET_CODE (symbol) == SYMBOL_REF ? SYMBOL_REF_DECL (symbol) : NULL_TREE,"
           " !!defer, TREE_ASM_WRITTEN (exp));"),
    3930: ("TREE_ASM_WRITTEN (decl) = TREE_ASM_WRITTEN (exp) = 1;",
           "IGCC_VA (8, decl, TREE_CODE (exp), 0);"),
    3956: ("assemble_constant_contents (exp, XSTR (symbol, 0), align,",
           "IGCC_VA (9, decl, align, sect->common.flags);"),
    4166: ("crtl->varasm.pool = create_constant_pool ();", "IGCC_VA (10, NULL_TREE, const_labelno, 0);"),
    4220: ("if (desc)", "if (desc) IGCC_VA (11, NULL_TREE, desc->labelno, pool == shared_constant_pool);"),
    4252: ("++const_labelno;", "IGCC_VA (4, NULL_TREE, desc->labelno, pool == shared_constant_pool);"),
    4442: ('targetm.asm_out.internal_label (asm_out_file, "LC", desc->labelno);',
           "IGCC_VA (12, NULL_TREE, desc->labelno, desc->align);"),
    4510: ("desc->mark = 1;", "IGCC_VA (13, NULL_TREE, desc->labelno, 1);"),
    4519: ("n_deferred_constants--;", "IGCC_VA (14, decl, n_deferred_constants, 0);"),
    4596: ("ASM_OUTPUT_DEF (asm_out_file, name, p);", "IGCC_VA (15, NULL_TREE, desc->labelno, ~desc->mark);"),
    4740: ("data->desc->mark = ~(*slot)->desc->labelno;",
           "IGCC_VA (16, NULL_TREE, data->desc->labelno, (*slot)->desc->labelno);"),
    4808: ("if (optimize", "IGCC_VA (17, NULL_TREE, const_labelno, 0);"),
    4813: ("}", "  IGCC_VA (18, NULL_TREE, const_labelno, 0);"),
    6961: ("section_htab = hash_table<section_hasher>::create_ggc (31);", "igcc_va::start ();"),
    8269: ("in_section = new_section;",
           "IGCC_VA (19, decl, new_section == text_section ? 1u"
           " : new_section == readonly_data_section ? 2u : new_section == data_section ? 3u : 0u,"
           " new_section->common.flags);"),
    8506: ("assemble_constant_contents (DECL_INITIAL (decl), XSTR (symbol, 0),",
           "IGCC_VA (20, decl, DECL_ALIGN (decl), block->sect->common.flags);"),
}


def render(root, base=False):
    data = (root / "gcc/varasm.cc").read_bytes()
    if sha256(data).hexdigest() != PIN:
        raise ValueError("expected original GNU GCC 16.2 gcc/varasm.cc")
    if base:
        return data
    lines = data.decode("utf8").split("\n")  # GCC contains form feeds
    if lines[83] != "static GTY(()) int const_labelno;":
        raise ValueError("unexpected counter declaration")
    lines[83] += "\n" + Path(__file__).with_name("events.inc").read_text() + "#line 85"
    for n, (anchor, stmt) in SITES.items():
        line = lines[n - 1]
        if line.strip() != anchor:
            raise ValueError(f"unexpected varasm site {n}")
        indent = line[:len(line) - len(line.lstrip())]
        lines[n - 1] = f"{indent}{stmt}\n#line {n}\n{line}"
    return "\n".join(lines).encode("utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--base", action="store_true")
    args = parser.parse_args()
    data = render(args.source, args.base)
    with args.output.open("xb") as stream:
        stream.write(data)


if __name__ == "__main__":
    main()
