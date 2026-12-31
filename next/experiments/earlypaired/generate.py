#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Select the two earlytypes lookup bodies in one experimental GCC 16.2 image."""
from argparse import ArgumentParser
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

spec = spec_from_file_location("earlytypes_source", Path(__file__).resolve().parents[1]/"earlytypes/generate.py")
early = module_from_spec(spec)
spec.loader.exec_module(early)

SIG = "static cxx_binding *\nget_class_binding (tree name, cp_binding_level *scope)\n"
END = "  return binding;\n}"
SWITCH = r"""static cxx_binding *
get_class_binding (tree name, cp_binding_level *scope)
{
  static const bool early = [] () {
    const char *mode = getenv ("IGCC_TEST_EARLYTYPES");
    const bool use = mode && mode[0] == '1';
    if (mode)
      fprintf (stderr, "igcc-earlytypes-mode=%d\n", use ? 1 : 0);
    return use;
  } ();
  return early ? igcc_leaf_binding (name, scope)
               : igcc_normal_binding (name, scope);
}"""


def render_pair(data, filename):
    original = early.render(data, baseline=True)
    trial = early.render(data)
    if any(t.count(SIG) != 1 for t in (original, trial)):
        raise ValueError("unexpected class binding signature")
    start = original.index(SIG)
    finish = original.index(END, start) + len(END)
    if original[:start] != trial[:start] or not trial.endswith(original[finish:]):
        raise ValueError("edits outside the measured overload")
    bodies = []
    for text, name in ((original, "igcc_normal_binding"), (trial, "igcc_leaf_binding")):
        end = text.index(END, start) + len(END)
        replacement = ("static cxx_binding * __attribute__ ((noinline))\n" + name
                       + " (tree name, cp_binding_level *scope)\n")
        bodies.append(text[start:end].replace(SIG, replacement))
    fragment = "\n\n".join([*bodies, SWITCH])
    reset = original[:finish].count("\n") + 2
    return (f'#line 1 "{filename}"\n' + original[:start] + fragment
            + f"\n#line {reset}\n" + original[finish + 1:])


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--base", action="store_true")
    args = cli.parse_args()
    path = args.source / early.UNIT
    data = path.read_bytes()
    if args.base:
        text = f'#line 1 "{path}"\n' + early.render(data, baseline=True)
    else:
        text = render_pair(data, path)
    with args.output.open("x") as out:
        out.write(text)
