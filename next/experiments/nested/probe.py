#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check both source identities, header suffixes, pragma once and recovery."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from trial import Job, compiler, digest, require
from bench import Parent, stage

LEAD = b"// two-level test\n\n"
INNER = LEAD + b'#pragma once\n\n#include "stable.hpp"\n'
SHARED = b"""#pragma once
#include <array>
void record(int);
template<int x> struct Tag { int value = x; };
"""
LEVELS = ("-O0", "-Og", "-O2")
STEPS = [
    ("a", 0), ("long_name", 0), ("repeat", 0), ("includes_a", 0), ("a", 0),
    ("warn", 0), ("broken", 1), ("bad_outer", 125), ("bad_inner", 125),
    ("missing", 125), ("other", 125), ("different_include", 125), ("linked", 125),
    ("a", 0),
]


def tree(base, extra=b""):
    base.mkdir()
    (base/"stable.hpp").write_bytes(SHARED + extra)
    (base/"different.hpp").write_bytes(SHARED)
    for i, name in enumerate(dict.fromkeys(step for step, _ in STEPS)):
        caption = LEAD if name != "bad_outer" else b"// a change here\n\n"
        header = "a" if name == "other" else name
        prefix = caption + f'#include "{header}.h"\n'.encode()
        inner = INNER
        if name == "bad_inner":
            inner = INNER.replace(b"test", b"demo")
        if name == "different_include":
            inner = INNER.replace(b"stable", b"different")
        body = f"""
struct Record_{name} {{ Tag<{i}> item; }};
inline int val_{name}() {{ return {i}+__LINE__; }}
const char *head_{name}[] = {{__FILE__, __FILE_NAME__, __BASE_FILE__, __TIMESTAMP__, __builtin_FILE()}};
int count_{name} = __INCLUDE_LEVEL__ + __COUNTER__;
""".encode()
        if name == "includes_a":
            body += b'#include "a.h"\nint previous(){return val_a();}\n'
        if name == "warn":
            body += b"#warning private_header\n"
        if name == "broken":
            body += b"int bad() { return does_not_exist; }\n"
        path = base/(name+".h")
        if name == "linked":
            path.symlink_to("a.h")
        elif name != "missing":
            path.write_bytes(inner + body)
            stamp = 1650000000 + i * 86400
            os.utime(path, (stamp, stamp))
        src = base/(name+".cpp")
        suffix = b""
        if name == "repeat":
            suffix += f'#include "{name}.h"\n'.encode()
        suffix += f"""
int use_{name}() {{ record(val_{header}()); return __LINE__ + __COUNTER__; }}
const char *root_{name}[] = {{__FILE__, __FILE_NAME__, __BASE_FILE__, __TIMESTAMP__, __builtin_FILE()}};
int depth_{name} = __INCLUDE_LEVEL__;
""".encode()
        src.write_bytes(prefix + suffix)
        stamp = 1641000000 + i * 3600
        os.utime(src, (stamp, stamp))


def job(base, name, level):
    path = base/(name+".cpp")
    cut = path.read_bytes().index(b'"\n')+2
    return Job(base, path, base, ["-std=c++20", level], cut, f"CMakeFiles/demo.dir/{name}.cpp.o")


def run(base, level, tool, ref, extra=b""):
    tree(base, extra)
    first = job(base, "a", level)
    records = []
    with Parent(first, tool) as parent:
        for name, expected in (STEPS if not extra else [("long_name", 125)]):
            ordinary = job(base, name, level)
            stage(parent, ordinary.source)
            candidate = parent.compile()
            if candidate.status != expected:
                print(name, "unexpected", candidate.status, candidate.diagnostics[-350:], flush=True)
            require(candidate.status == expected, "unexpected request status")
            row = dict(name=name, candidate=candidate.signatures())
            if expected == 125:
                require(candidate.obj is candidate.deps is None and b"igcc-resume:" in candidate.diagnostics,
                        "incomplete refusal")
            else:
                control = ordinary.direct(tool)
                release = ordinary.direct(ref)
                candidate.check(control)
                control.check(release)
                row.update(direct=control.signatures(), released=release.signatures())
                if expected == 0:
                    require(bytes(ordinary.source) in candidate.deps
                            and bytes(ordinary.source.with_suffix(".h")) in candidate.deps
                            and bytes(ordinary.source) in candidate.obj
                            and bytes(ordinary.source.with_suffix(".h")) in candidate.obj,
                            "stale paths")
            records.append(row)
    return records


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("ref", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    require(not args.out.exists(), "output exists")
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        tool, ref = args.tool.absolute(), args.ref.absolute()
        doc = dict(format=1, compiler=compiler(tool), reference=compiler(ref), script=digest(Path(__file__).read_bytes()),
                   series={f: run(root/f, f, tool, ref) for f in LEVELS},
                   base_file=run(root/"base", "-O0", tool, ref, b"const char *origin=__BASE_FILE__;\n"),
                   debug=run(root/"debug", "-g", tool, ref, b"// debug\n"))
        with args.out.open("x") as f:
            json.dump(doc, f, indent=2, sort_keys=True)
            f.write("\n")
    print(len(LEVELS)*len(STEPS)+2, "requests checked")
