#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Retain exp2's ordinary limits and check headroom only at a pending collection."""
from argparse import ArgumentParser
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path

HERE = Path(__file__).resolve().parent
START = "static int\nigcc_limit_line ("
BUDGET = "static bool\nigcc_memory_budget ("
END = "\n}\n#endif"
CONDITION = """#if defined (IGCC_EARLY_RETURN) && defined (_SC_NPROCESSORS_ONLN) \\
    && !defined (ENABLE_GC_ALWAYS_COLLECT) && !defined (ENABLE_GC_CHECKING)
"""
GATE = """  if (igcc_may_wait (G.allocated,
                     mode == GGC_COLLECT_HEURISTIC && !G.context_depth
                     && !igcc_reclaim_failed && !flag_checking
                     && !global_options_set.x_param_ggc_min_heapsize
                     && !global_options_set.x_param_ggc_min_expand
                     && (param_ggc_min_heapsize == 256 * ONE_K
                         || param_ggc_min_heapsize == 320 * ONE_K)
                     && param_ggc_min_expand == 100
                     && !plugins_active_p ()))
    return;
"""


def once(code, old, new):
    if not old or code.count(old) != 1:
        raise ValueError("unexpected GCC layout")
    return code.replace(old, new)


def helper(code):
    a = code.index(START)
    b = code.index(BUDGET,a)
    end = code.index(END,b) + 2
    old = code[b:end]
    # Use the very same path and ancestor checks as the exp2 startup heuristic.
    extra = once(old, "igcc_memory_budget", "igcc_remaining")
    extra = once(extra, "double *bytes", "unsigned long long *room")
    extra = once(extra, "else if (number < *bytes)\n            *bytes = number;",
                 "else if (!igcc_charge (root, path, number, room))\n            return false;")
    return code[a:b], old, (HERE/"budget.inc").read_text() + "\n" + extra + "\n"


def render(root, mode):
    if mode not in ("base", "trial"):
        raise ValueError("unexpected mode")
    spec = spec_from_file_location("slots", HERE.parents[1]/"leafpilot/slots/generate.py")
    slots = module_from_spec(spec)
    spec.loader.exec_module(slots)
    units = slots.render(root,"base")
    if mode == "base":
        return units
    common = units["ggc-common"]
    _, old, extra = helper(common)
    probe = "extern bool igcc_probe_room ();\n"
    units["ggc-common"] = once(common, old, old+"\n\n"+extra+probe+(HERE/"probe.inc").read_text())
    page = units["ggc-page"]
    begin = "void\nggc_collect (enum ggc_collect mode)"
    page = once(page, begin, CONDITION + probe+(HERE/"gate.inc").read_text()+"#endif\n\n"+begin)
    pos = "  timevar_push (TV_GC);\n  if (GGC_DEBUG_LEVEL >= 2)"
    page = once(page, pos, CONDITION + GATE + "#endif\n\n"+pos)
    trim = "void\nggc_trim ()\n{\n"
    page = once(page, trim, trim+CONDITION+"  igcc_next_probe = 0;\n#endif\n")
    units["ggc-page"] = page
    return units


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("mode", choices=("base","trial"))
    a = cli.parse_args()
    if a.out.resolve().is_relative_to(a.root.resolve()) or a.out.is_symlink():
        cli.error("select a separate output directory")
    for name, src in render(a.root.resolve(strict=True), a.mode).items():
        with (a.out/(name+".cc")).open("x") as output:
            output.write(src)
