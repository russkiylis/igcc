#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate a private GCC 16.2 parser with a cursor on the last template parameter."""
from argparse import ArgumentParser
from hashlib import sha256
from io import StringIO
from pathlib import Path
import os
from difflib import unified_diff

UNIT = "gcc/cp/parser.cc"
PIN = "ceafcd2ad836728eff4861eae016710dfefe8d83ec6539c47309d9b22871eb7e"
START = "cp_parser_template_parameter_list (cp_parser* parser)\n{\n  tree parameter_list = NULL_TREE;"
END = "      /* If the next token is not a `,'"
APPEND = """      /* Both append helpers return the head they were given, or the
         new node for an empty list.  As for implicit parameters, pass
         only the tail so tree_last sees at most one node.  Keep error
         placeholders in the same chain for index and scope recovery.  */
      tree chain;
      if (parameter != error_mark_node)
        chain = process_template_parm (tail, parm_loc, parameter,
                                       is_non_type, is_parameter_pack);
      else
        chain = chainon (tail, build_tree_list (parameter, parameter));

      if (tail)
        tail = TREE_CHAIN (tail);
      else
        parameter_list = tail = chain;
      gcc_checking_assert (tail && !TREE_CHAIN (tail));

"""


def render(data, baseline=False, filename=None):
    if sha256(data).hexdigest() != PIN:
        raise ValueError("expected pristine GNU GCC 16.2 " + UNIT)
    text = data.decode()
    if not baseline:
        if text.count(START) != 1:
            raise ValueError("unexpected template list declaration")
        head = text.index(START) + len(START)
        left = text.index("      /* Add it to the list.  */", head)
        right = text.index(END, left)
        if (text[head:right].count("process_template_parm (parameter_list,") != 1
                or text[left:right].count("chainon (parameter_list, err_parm)") != 1):
            raise ValueError("unexpected parameter append")
        reset = "#line %d\n" % (text.count("\n", 0, right) + 1) if filename else ""
        text = (text[:head] + "\n  tree tail = NULL_TREE;" + text[head:left]
                + APPEND + reset + text[right:])
    if filename:
        text = f'#line 1 "{filename}"\n' + text
    return text


def patch_text(data, result):
    # GCC contains form feeds. Only LF advances a source line in patch offsets.
    diff = unified_diff(StringIO(data.decode()).readlines(), StringIO(result).readlines(),
                        "a/" + UNIT, "b/" + UNIT)
    # Match git diff --suppress-blank-empty for blank context lines only.
    return "".join("\n" if line == " \n" else line for line in diff)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--base", action="store_true")
    cli.add_argument("--diff", action="store_true")
    cli.add_argument("--paired", action="store_true", default=os.environ.get("IGCC_PARMTAIL_BUILD") == "paired")
    args = cli.parse_args()
    if args.paired and (args.base or args.diff):
        cli.error("--paired creates only a complete test image source")
    path = args.source / UNIT
    data = path.read_bytes()
    if os.environ.get("IGCC_PARMTAIL_BUILD") == "vectors":
        if args.paired or args.diff:
            cli.error("vector tracing requires a standalone compiler")
        from vectors import traced
        result = traced(data, args.base, path)
    elif args.paired:
        from paired_source import render_pair
        result = render_pair(data, path)
    else:
        result = render(data, args.base, None if args.diff else path)
    if args.diff:
        result = patch_text(data, result)
    with args.output.open("xb") as out:
        out.write(result.encode())


if __name__ == "__main__":
    main()
