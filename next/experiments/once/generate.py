#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Try a second file link while preserving candidate order, import behavior and exact comparisons."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
PIN = "fea8b715758698e16ccaf97b54c7cdf181eb18116c5a75c28ae78f4f10b3c90d"


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError("ambiguous or missing anchor: "+old[:48])
    return text.replace(old, new)


def generate(path, instrument):
    data = path.read_bytes()
    if sha256(data).hexdigest() != PIN:
        raise ValueError("expected libcpp/files.cc from GCC 16.2.0")
    text = data.decode()
    member = "  struct _cpp_file *next_file;"
    text = replace(text, member, member+"\n  struct _cpp_file *earlier_once;")
    # Also handle the exceptional search path and the base64 embed case.
    # Additional embedded ranges inserted in the middle can never be
    # candidates. The ordinary list and its destruction remain untouched.
    text, n = re.subn(r"file->next_file = pfile->all_files;\n[ \t]*pfile->all_files = file;",
                      "igcc_link (pfile, file);", text)
    if n != 3:
        raise ValueError("file list insertions changed")
    helpers = (HERE/"links.inc").read_text()
    if instrument:
        helpers = (HERE/"measure.inc").read_text()+"\n"+helpers
        helpers = replace(helpers, "  entry->next_file = head;",
                          "  if (!igcc_once)\n    {\n      entry->next_file = head;\n"
                          "      r->all_files = entry;\n      return;\n    }\n  entry->next_file = head;")
        helpers = replace(helpers, "  _cpp_file *previous = r->all_files;",
                          "  if (!igcc_once)\n    return;\n  _cpp_file *previous = r->all_files;\n"
                          "  if (igcc_once == 2 && !entry->once_only)\n"
                          "    { ++igcc_marks; igcc_late += previous != entry; }")
        helpers = replace(helpers, "      if (it == entry)",
                          "      if (igcc_once == 2)\n        ++igcc_postponed;\n      if (it == entry)")
    pos = "static bool open_file (_cpp_file *file);"
    text = replace(text, pos, helpers+"\n"+pos)
    mark = "  pfile->seen_once_only = true;"
    text = replace(text, mark, "  igcc_mark (pfile, file);\n"+mark)
    loop = "  for (_cpp_file *f = pfile->all_files; f; f = f->next_file)\n    {\n      if (f == file)"
    guard = "  if (igcc_once == 2)\n    igcc_compare_order (pfile, import);\n" if instrument else ""
    all_files = "import || !igcc_once" if instrument else "import"
    text = replace(text, loop, guard+"  const bool all = "+all_files+";\n"
                   "  for (_cpp_file *f = pfile->all_files; f;\n"
                   "       f = all ? f->next_file : f->earlier_once)\n    {\n      if (f == file)")
    return text


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--instrument", action="store_true")
    args = cli.parse_args()
    text = generate(args.source/"libcpp/files.cc", args.instrument)
    with args.out.open("x") as out:
        out.write(text)
