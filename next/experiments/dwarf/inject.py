#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Test DWARF line and declaration information while retaining the verbose-macro refusal."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

PARSER="306db7aa0ea338aa9790b5b55c4d3a4ead567bdaf3cc649d5411c2632ace6908"
OLD="  if (write_symbols != NO_DEBUG || flag_verbose_asm || flag_record_gcc_switches"
CANDIDATE="""  // DWARF 4/5 emits the main CU name and start-of-assembly directive
  // after parsing. Verbose macro info has already captured source names.
  bool plain_dwarf = (write_symbols == DWARF2_DEBUG
                      && (debug_info_level == DINFO_LEVEL_TERSE
                          || debug_info_level == DINFO_LEVEL_NORMAL)
                      && (dwarf_version == 4 || dwarf_version == 5)
                      && !dwarf_split_debug_info);
  if ((write_symbols != NO_DEBUG && !plain_dwarf)
      || flag_verbose_asm || flag_record_gcc_switches"""


def generate(data):
    if sha256(data).hexdigest()!=PARSER or data.count(OLD.encode())!=1:
        raise ValueError("expected the lab3 parser")
    return data.replace(OLD.encode(),CANDIDATE.encode())


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("base",type=Path)
    cli.add_argument("destination",type=Path)
    opts=cli.parse_args()
    out=generate(opts.base.read_bytes())
    with opts.destination.open("xb") as target:
        target.write(out)
