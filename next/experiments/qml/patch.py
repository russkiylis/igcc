#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Amend one lexer file in the watched parser. Verify each input before reusing native objects."""
from argparse import ArgumentParser
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"watch"))
import generate


def amend(text):
    text = generate.before(text, "bool\nigcc_reload (cpp_reader *r)\n{",
                           (HERE/"header.inc").read_text()+"\n")
    text = generate.before(text, "      else if (src.len >= igcc_cut && !memcmp",
                           """      else if (igcc_qml_parent ())
        outer = igcc_qml_header (src.data, src.len);
""")
    return generate.change(text, "bool\nigcc_single_include ()\n{",
                           """bool
igcc_single_include ()
{
  if (igcc_qml_parent ())
    return true;""")


def transform(source, output, base=None):
    with TemporaryDirectory() as tmp:
        dest = Path(tmp)
        generate.generate(source, dest)
        for path in sorted(dest.glob("*.cc")):
            data = path.read_bytes()
            if base and (base/path.name).read_bytes() != data:
                raise ValueError("mismatched compiler input: "+path.name)
            if path.name == "lex.cc":
                data = amend(data.decode()).encode()
            with (output/path.name).open("xb") as f:
                f.write(data)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("base", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    transform(args.source, args.output, args.base)
