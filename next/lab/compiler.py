#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile the three Linux experiments into one separate cc1plus, with per-process mode selection."""
from argparse import ArgumentParser
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("siblings", HERE.parent/"experiments/siblings/generate.py")
siblings = importlib.util.module_from_spec(spec)
spec.loader.exec_module(siblings)
change, before = siblings.change, siblings.before


def combine(units):
    src = units["lex"]
    src = before(src, "bool\nigcc_arm (cpp_reader *r, size_t bytes)",
                 "bool igcc_inside_header;\n\n")
    src = before(src, "  // Save the original bytes.  _cpp_clean_line modifies its input.",
                 """  const char *inner = getenv ("IGCC_EXPERIMENT_NESTED");
  if (inner && strcmp (inner, "1"))
    return false;
  igcc_inside_header = inner != nullptr;

""")
    src = change(src, "if (!igcc_inner (b))",
                 """if (igcc_inside_header
      ? !igcc_inner (b)
      : (b != igcc_main || b->next_line != b->buf + igcc_cut))""")
    src = change(src, "  cpp_buffer *b = r->buffer->prev;\n  if (!igcc_pending",
                 """  cpp_buffer *b = r->buffer;
  if (b && igcc_inside_header)
    b = b->prev;
  if (!igcc_pending""")
    src = change(src, "  size_t outer = src.data ? igcc_check_pair (r, src.data, src.len) : 0;",
                 """  size_t outer = 0;
  if (src.data)
    {
      if (igcc_inside_header)
        outer = igcc_check_pair (r, src.data, src.len);
      else if (src.len >= igcc_cut && !memcmp (igcc_prefix, src.data, igcc_cut))
        outer = igcc_cut;
    }""")
    src = change(src, "  b->cur = b->line_base = b->next_line = b->buf + outer;",
                 """  b->next_line = b->buf + outer;
  if (igcc_inside_header)
    b->cur = b->line_base = b->next_line;""")
    units["lex"] = src

    files = before(units["files"], "extern bool igcc_saw_base_file;",
                   "extern bool igcc_inside_header;\n")
    files = change(files, "  cpp_buffer *b = r->buffer->prev;\n  _cpp_file *old = r->main_file;",
                   """  cpp_buffer *b = r->buffer;
  if (b && igcc_inside_header)
    b = b->prev;
  _cpp_file *old = r->main_file;""")
    # Detach the old lookup key in both sibling modes. A later
    # __has_include or direct inclusion must not see a discarded input.
    files = change(files, "|| !igcc_private_header (r, from, to))",
                   "|| (igcc_inside_header && !igcc_private_header (r, from, to)))")
    units["files"] = files
    parser = before(units["parser"], "extern bool igcc_single_include ();",
                    "extern bool igcc_inside_header;\n")
    parser = change(parser, "if (n != 1 || request != 's'",
                    "if (n != 1 || (request != 's' && (request != 'c' || igcc_inside_header))")
    units["parser"] = parser


def generate(source, output):
    with TemporaryDirectory() as scratch:
        stage = Path(scratch)
        siblings.generate(source, stage, banner=True, large=True, nested=True)
        units = {f.stem: f.read_text() for f in stage.glob("*.cc")}
        combine(units)
        for name, src in sorted(units.items()):
            with (output/(name+".cc")).open("x") as out:
                out.write(src)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    generate(args.source, args.output)
