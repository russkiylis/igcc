# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate two local parser bodies selected once per process. Experiments only."""
from generate import START, render

SIG = "static tree\n" + START.split("\n")[0]
END = "  return end_template_parm_list (parameter_list);\n}"
SWITCH = r"""static tree
cp_parser_template_parameter_list (cp_parser* parser)
{
  static const bool cursor = [] () {
    const char *mode = getenv ("IGCC_TEST_PARMTAIL");
    const bool use = mode && mode[0] == '1';
    if (mode)
      fprintf (stderr, "igcc-parmtail-mode=%d\n", use ? 1 : 0);
    return use;
  } ();
  return cursor ? igcc_tail_list (parser) : igcc_head_list (parser);
}"""


def render_pair(data, filename):
    original = render(data, True)
    trial = render(data)
    if any(t.count(SIG) != 1 for t in (original, trial)):
        raise ValueError("unexpected parser signature")
    start = original.index(SIG)
    finish = original.index(END, start) + len(END)
    if original[:start] != trial[:start] or not trial.endswith(original[finish:]):
        raise ValueError("edits outside the measured function")
    bodies = []
    for text, name in ((original, "igcc_head_list"), (trial, "igcc_tail_list")):
        end = text.index(END, start) + len(END)
        body = text[start:end].replace(SIG, "static tree __attribute__ ((noinline))\n" + name +
                                       " (cp_parser* parser)")
        bodies.append(body)
    fragment = "\n\n".join([*bodies, SWITCH])
    reset = original[:finish].count("\n") + 2
    return (f'#line 1 "{filename}"\n' + original[:start] + fragment
            + f"\n#line {reset}\n" + original[finish + 1:])
