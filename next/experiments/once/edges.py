#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Adversarial include orders and aliases. Keep the released compiler as a third control."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from screen import ENV, Job, REFERENCE, TIMEOUT, compiler, digest, preprocess, require

CASES = {
    "alias": '#include "a.h"\n#include "via-symlink.h"\n#include "hard.h"\n',
    "same": '#include "a.h"\n#include "same.h"\n#include "other.h"\n',
    "different-time": '#include "repeat.h"\n#include "old.h"\n',
    "late": '#include "early.h"\n#include "end.h"\n#include "early.h"\n',
    "while-open": '#include "nested.h"\n#include "via-symlink.h"\n',
    "import": '#include "a.h"\n#include "empty.h"\n#include "other.h"\n#import "empty.h"\n#import "b.h"\n',
    "guard": '#include "a.h"\n#include "guard.h"\n#include "guard.h"\n#include "other.h"\n',
    "negative": '#include "a.h"\n#if __has_include("absent.h")\n#error unexpected\n#endif\n#include "b.h"\n',
    "embed": ('#include "a.h"\nunsigned char v[] = {\n#embed "tiny.bin" limit(2)\n};\n'
              'unsigned char w[] = {\n#embed "tiny.bin" limit(4)\n};\n#include "b.h"\n'),
    "bom": '#include "a.h"\n#include "byte.h"\n#include "byte-copy.h"\n#include "b.h"\n',
}

ONCE = b"#pragma once\nstruct A { int x; };\n"
REPEAT = b"#pragma once\nstatic_assert(__COUNTER__ >= 0);\n"
BOM = b"\xef\xbb\xbf#pragma once\nstruct Byte { int x; };\n"
HEADERS = {
    "a.h": ONCE, "same.h": ONCE, "other.h": ONCE.replace(b"A ", b"C "),
    "byte.h": BOM, "byte-copy.h": BOM, "repeat.h": REPEAT, "old.h": REPEAT,
    "b.h": b"#pragma once\nstruct B {};\n",
    "early.h": b'#include "b.h"\n#include "empty.h"\n#pragma once\nstruct Early {};\n',
    "end.h": b'#include "early.h"\n#pragma once\n#pragma once\n',
    "empty.h": b"// empty\n",
    "nested.h": b'#pragma once\n#include "a.h"\n#include "nested-copy.h"\n',
    "guard.h": b'#ifndef IGCC_GUARD\n#define IGCC_GUARD\n#include "a.h"\n#endif\n',
    "tiny.bin": b"\x01\xff\x00\x82",
}
HEADERS["nested-copy.h"] = HEADERS["nested.h"]


def materialize(root):
    for name, contents in HEADERS.items():
        p = root/name
        p.write_bytes(contents)
        stamp = 1729000000 if name == "old.h" else 1735000000
        os.utime(p, (stamp, stamp))
    (root/"via-symlink.h").symlink_to("a.h")
    os.link(root/"a.h", root/"hard.h")


def object_files(job, tool, index):
    job.reset()
    env = dict(ENV)
    if index:
        env["IGCC_EXPERIMENT_ONCE"] = "on"
    r = subprocess.run(job.command(tool), env=env, cwd=job.cwd, stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=TIMEOUT)
    require(r.returncode == 0 and not r.stdout, r.stderr[-400:])
    require(job.obj.stat().st_size and job.dep.stat().st_size, "missing output")
    return dict(obj=digest(job.obj.read_bytes()), deps=digest(job.dep.read_bytes()), stderr=digest(r.stderr))


def series(root, tool):
    materialize(root)
    doc = dict(format=1, script=digest(Path(__file__).read_bytes()), compiler=compiler(tool),
               reference=compiler(REFERENCE), cases={})
    for name, src in CASES.items():
        job = Job(root, root/(name+".cpp"), root, ["-std=c++26", "-O2", "-frandom-seed=case"], 0)
        job.write(src.encode())
        row = dict(source=digest(src.encode()))
        for side, command, mode in (("control", tool, None), ("index", tool, "on"),
                                    ("validation", tool, "check"), ("released", REFERENCE, None)):
            result, counts = preprocess(job, command, mode, root/"output.ii")
            if counts is not None:
                row["counts"] = counts
            else:
                result["compiled"] = object_files(job, command, bool(mode))
            row[side] = result
        require(row["released"] == row["control"] == row["index"], name+" differs")
        require(row["validation"] == {k: v for k, v in row["control"].items() if k != "compiled"},
                name+" validation differs")
        doc["cases"][name] = row
    return doc


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    require(not args.output.exists(), "output exists")
    with TemporaryDirectory() as tmp:
        doc = series(Path(tmp).resolve(), args.tool.absolute())
    print(len(doc["cases"]), "matching cases")
    with args.output.open("x") as stream:
        json.dump(doc, stream, indent=2, sort_keys=True)
        stream.write("\n")
