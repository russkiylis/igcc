#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Inspect a refusal to save a lab2 prefix without recording source or directory names."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

PIN = "ad8eee26d0df23beda88283e8526966abc91c492114543f3bb18870544b92dea"
HERE = Path(__file__).resolve().parent
MODES = ("trace","directory","directory-trace","resolved")


def change(s, before, after):
    if s.count(before) != 1:
        raise ValueError(before)
    return s.replace(before, after)


def trace(src):
    marker = "static bool igcc_unsupported;"
    src = change(src, marker, marker+r"""
static bool
igcc_note (unsigned reason, unsigned kind = 9, unsigned detail = 0)
{
  if (!igcc_unsupported)
    {
      int saved = errno;
      fprintf (stderr, "igcc-input %u %u %u %u %u %u %u\n", reason, kind,
               detail, igcc_dirs, igcc_hits, igcc_misses, igcc_bytes);
      errno = saved;
    }
  return true;
}
""")
    parts = src.split("igcc_unsupported = true;")
    reasons = ("1, kind, n", "2, kind, errno", "3, kind, rec->state.st_mode & S_IFMT", "4", "5")
    if len(parts) != len(reasons)+1:
        raise ValueError("unsupported reasons")
    src = parts[0]+"".join("igcc_unsupported = igcc_note ("+r+");"+p for r,p in zip(reasons,parts[1:]))
    return change(src, "    ok = igcc_matches (p);",
                  "    if (!igcc_matches (p))\n      ok = !igcc_note (6, p->kind, p->error);")


def directory(src):
    src = change(src, "enum igcc_kind { igcc_directory, igcc_header, igcc_pch };",
                 "enum igcc_kind { igcc_directory, igcc_header, igcc_pch, igcc_skipped_directory };")
    marker = "static bool\nigcc_matches (const igcc_input *record)"
    src = change(src,marker,(HERE/"directory.inc").read_text()+"\n"+marker)
    old = "  // Saving a .cpp beside a header often changes the directory timestamp."
    src = change(src,old,"""  if (record->kind == igcc_skipped_directory
      && !igcc_still_directory (record->path, old))
    return false;
"""+old)
    mark = """  else if (kind == igcc_header && S_ISREG (rec->state.st_mode))
    ++igcc_hits;"""
    return change(src,mark,mark+"""
  else if (kind == igcc_header && S_ISDIR (rec->state.st_mode))
    {
      rec->kind = igcc_skipped_directory;
      ++igcc_misses;
    }""")


def resolved(src):
    global_scope="namespace {\nenum igcc_kind"
    src=change(src,global_scope,"static char *maybe_shorter_path (const char *);\n\n"+global_scope)
    src=change(src,"  const char *path;\n  struct stat state;","  const char *path;\n  const char *spelling;\n  struct stat state;")
    src=change(src,"  rec->path = xstrdup (path);","  rec->path = xstrdup (path);\n  rec->spelling = nullptr;")
    old="static bool\nigcc_matches (const igcc_input *record)"
    src=change(src,old,(HERE/"resolved.inc").read_text()+"\n"+old)
    marker="  if (record->kind == igcc_skipped_directory"
    src=change(src,marker,"  if (!igcc_same_spelling (record))\n    return false;\n"+marker)
    marker="\t  char * canonical_path = maybe_shorter_path (path);"
    return change(src,marker,marker+"\n          if (pfile->main_file)\n            igcc_note_spelling (path, canonical_path);")


def generate(data, mode):
    if sha256(data).hexdigest() != PIN or mode not in MODES:
        raise ValueError("expected lab2 files.cc and known mode")
    src = data.decode()
    if mode=="resolved":
        src = resolved(directory(src))
    elif mode.startswith("directory"):
        src = directory(src)
    if mode.endswith("trace"):
        src = trace(src)
    return src.encode()


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("input",type=Path)
    cli.add_argument("output",type=Path)
    cli.add_argument("mode",choices=MODES)
    args=cli.parse_args()
    buf=generate(args.input.read_bytes(),args.mode)
    with args.output.open("xb") as f:
        f.write(buf)
