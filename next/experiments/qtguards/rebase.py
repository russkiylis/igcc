#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Apply guarded-header switching on top of lab4's corrected system header tracking."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from importlib.util import module_from_spec,spec_from_file_location

HERE=Path(__file__).resolve().parent


def local(path):
    spec=spec_from_file_location(path.replace("/", "_"),HERE.parent/(path+".py"))
    module=module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prepare=local("guarded/prepare")
history=local("search/history")

LAB4="4ae72866acc7217e5a49cec46c344154920eb384726a6eea3530cce33fe12e9a"
FIRST="4b0f074d8a4a722b8ec27de936af4c42269047826b5d52602dbe9622c536dd84"
LEX="6b5540fce39612036e8e77fdb3cde653c01433ff467367fa0c5c0522c1360af1"


def rebuild(original,current,first):
    # Check both composition orders before compiling the result.
    if (sha256(current).hexdigest()!=LAB4 or history.generate(original,"resolved")!=current or
        sha256(first).hexdigest()!=FIRST or prepare.files(original.decode()).encode()!=first):
        raise ValueError("need both pinned file trackers")
    code=prepare.files(current.decode())
    if code!=history.resolved(history.directory(first.decode())):
        raise ValueError("guard switch interfered with include path handling")
    return code.encode()


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for name in ("combined","guard","out"):
        cli.add_argument(name,type=Path)
    args=cli.parse_args()
    raw=rebuild((args.combined/"lab2.input").read_bytes(),(args.combined/"files.cc").read_bytes(),
                (args.guard/"files.cc").read_bytes())
    lexer=(args.guard/"lex.cc").read_bytes()
    if sha256(lexer).hexdigest()!=LEX:
        raise ValueError("wrong test lexer")
    for k,v in (("files",raw),("lex",lexer)):
        with (args.out/(k+".cc")).open("xb") as f:
            f.write(v)
