#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a separate fixed-family clean compilation experiment."""
from argparse import ArgumentParser
from hashlib import sha256
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent

spec = importlib.util.spec_from_file_location("single_unit", HERE.parent/"resume/generate.py")
single = importlib.util.module_from_spec(spec)
spec.loader.exec_module(single)
change, before = single.change, single.before
MORE = {
    "libcpp/files.cc": "fea8b715758698e16ccaf97b54c7cdf181eb18116c5a75c28ae78f4f10b3c90d",
    "libcpp/mkdeps.cc": "ab83240b10b8af76a9771322de8e96746888847fa344263bef822517feb44a7a",
    "libcpp/macro.cc": "c3742009c5993d4fc8f0e99321456dab00cf2e2dde30c7c93a1f8ce71a779c76",
}


def parser(text):
    text = single.frontend(text)
    text = before(text, '#include "parser.h"', '#include "target.h"\n')
    text = before(text, "namespace {\n  bool igcc_requested;",
                  "extern bool igcc_sibling (cpp_reader *, const char *, const char *);\n")
    text = before(text, "extern bool igcc_sibling (cpp_reader *, const char *, const char *);",
                  "extern bool igcc_single_include ();\n")
    code = (HERE/"identity.inc").read_text()
    text = before(text, "    const bool parser_diagnostics =",
                  "    igcc_prefix_messages = igcc_diagnostic_position () != 0;\n")
    text = before(text, "  void\n  igcc_begin ()", code + "\n")
    text = before(text, "    igcc_requested = true;",
                  "    igcc_initial_asm = asm_out_file ? ftello (asm_out_file) : -1;\n")
    text = before(text, "    for (;;)\n      {\n        char request;", "    char mode = 0;\n")
    text = change(text, "        if (n != 1 || request != 'c')",
                  """        if (n != 1 || (request != 'c' && request != 's')
            || (mode && mode != request))""")
    text = before(text, "        pid_t pid = fork ();",
                  """        mode = request;
        char name[256] = {};
        if (request == 's')
          igcc_read_name (name);
""")
    return before(text, "            if (!igcc_reload (parse_in))",
                  """            if (request == 's')
              igcc_select_sibling (name, fd, offset);
""")


def macro(text):
    text = before(text, "const uchar *\n_cpp_builtin_macro_text (", "bool igcc_saw_base_file;\n\n")
    return before(text, "\t    name = _cpp_get_file_name (pfile->main_file);",
                  "\t    igcc_saw_base_file = true;\n")


def generate(source, output, *, banner=False, large=False, nested=False):
    units = {}
    for path, expected in (single.SOURCE | MORE).items():
        data = (source/path).read_bytes()
        if sha256(data).hexdigest() != expected:
            raise ValueError(f"unexpected {path}")
        name = Path(path).stem
        text = data.decode()
        if name in ("parser", "lex", "macro"):
            text = {"parser": parser, "lex": single.libcpp, "macro": macro}[name](text)
            if name == "lex":
                text += "\n" + (HERE/("banner.inc" if banner else "prefix.inc")).read_text()
        else:
            text += "\n" + (HERE/(name+".inc")).read_text()
        if name == "parser" and large:
            text = change(text, "vec_safe_reserve_exact (lexer->buffer, 131072);",
                          "vec_safe_reserve_exact (lexer->buffer, 2097152);")
        units[name] = text
    if nested:
        if not banner:
            raise ValueError("the nested experiment requires --banner")
        path = HERE.parent/"nested/rewrite.py"
        patch_spec = importlib.util.spec_from_file_location("nested", path)
        patch = importlib.util.module_from_spec(patch_spec)
        patch_spec.loader.exec_module(patch)
        patch.patch(units, change, before)
    for name, text in units.items():
        with (output/(name+".cc")).open("x") as f:
            f.write(text)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--banner", action="store_true", help="allow a restricted line-comment banner")
    cli.add_argument("--large", action="store_true", help="reserve more C++ tokens for heavily templated files")
    cli.add_argument("--nested", action="store_true", help="stop inside the source's private .h file")
    args = cli.parse_args()
    generate(args.source, args.output, banner=args.banner, large=args.large, nested=args.nested)
