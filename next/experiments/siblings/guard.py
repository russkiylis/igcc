#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare individual objects, diagnostic streams and -MD output across input changes."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from bench import PREFIX, Job, Parent, compiler, digest, require, stage

HEADER = b"""#pragma once
struct Token { int id; };
#define WHERE __FILE__ " " __FILE_NAME__ " " __BASE_FILE__
#define FUNC(v) static Token make_token() {return Token{v};}
"""
BODY = b"""#include "late.hpp"
namespace {
FUNC(42)
struct A { A() { record(make_token()); } };
A instance;
}
const char *paths[] = {WHERE, __TIMESTAMP__, __builtin_FILE(), __DATE__, __TIME__};
int lines[] = {__LINE__, __builtin_LINE(), __COUNTER__};
"""
BAD = b"int f(Token t) { return t.not_a_member; }\n"
PLAIN = b"int other(Token t) { return t.id; }\n"
PROFILES = ["-O0", "-Og", "-O2"]
NEGATIVES = {
    "debug": ("-g", b"", PREFIX, "assembly"),
    "record-switches": ("-frecord-gcc-switches", b"", PREFIX, "assembly"),
    "verbose-asm": ("-fverbose-asm", b"", PREFIX, "assembly"),
    "base-file": ("", b"const char *name = __BASE_FILE__;\n", PREFIX, "switch"),
    "prefix-warning": ("", b"#warning keep origin\n", PREFIX, "literal"),
    "prefix-statement": ("", b"", PREFIX + b"using Alias = Token;\n", "literal"),
    "nested-path": ("", b"", b'#include "./stable.hpp"\n', "literal"),
    "custom-target": ("", b"", PREFIX, "switch"),
}
VARIANTS = [
    ("a.cpp", BODY, 0), ("another_long-file_name.cpp", BODY, 0),
    ("source.cpp", BAD, 1), ("a.cpp", BODY, 0),
    ("warning.cpp", b"#warning body\n" + PLAIN, 0),
    ("line.cpp", b'#line 456 "generated.hpp"\n' + BODY, 0),
    ("changed.cpp", PLAIN, 125), ("short.cpp", PLAIN, 125),
    ("missing.cpp", None, 125), ("symlink.cpp", None, 125),
    ("a.cpp", BODY, 0),
]


def setup(root, header):
    root.mkdir()
    (root/"stable.hpp").write_bytes(HEADER + header)
    (root/"late.hpp").write_bytes(b"void record(Token);\n")


def unit(root, name, flags, content, prefix=PREFIX, target=None):
    path = root/name
    if content is not None and not path.exists():
        path.write_bytes(prefix + content)
        stamp = 1600000000 + len(name) * 86400
        os.utime(path, (stamp, stamp))
    return Job(root, path, root, ["-std=c++20", *flags], len(prefix),
               target or "CMakeFiles/samples.dir/" + name + ".o")


def compare(parent, job, tool, ref, status, reason=None):
    stage(parent, job.source)
    candidate = parent.compile()
    row = dict(file=job.source.name, candidate=candidate.signatures())
    if candidate.status == 125:
        require(candidate.obj is None and candidate.deps is None, "partial output on refusal")
        require(b"igcc-resume:" in candidate.diagnostics, "unidentified refusal")
        if reason:
            require(reason.encode() in candidate.diagnostics,
                    f"wrong reason {reason}: {candidate.diagnostics[-220:]!r}")
        row["reason"] = reason
    if status != 125 or reason:
        control = job.direct(tool)
        released = job.direct(ref)
        control.check(released)
        row.update(direct=control.signatures(), released=released.signatures())
        if status == 125:
            control.success()
        else:
            for key in ("status", "obj", "deps", "stderr"):
                if row["candidate"][key] != row["direct"][key]:
                    row.setdefault("different", []).append(key)
            if "different" in row:
                print(job.source.name, row["different"], candidate.diagnostics[-200:],
                      control.diagnostics[-200:], flush=True)
            if status == 0:
                control.success()
                require(control.deps.startswith(job.target.encode() + b":")
                        and bytes(job.source) in control.deps, "bad control dependency")
    if candidate.status != status:
        row["expected"] = status
        print(job.source.name, "unexpected status", candidate.status, status,
              candidate.diagnostics[-200:], flush=True)
    return row


def series(root, tool, ref, flags):
    setup(root, b"")
    jobs = []
    for filename, body, status in VARIANTS:
        job = unit(root, filename, flags, body)
        if filename == "changed.cpp":
            job.source.write_bytes(b'#include "other.hpp"\n' + body)
        if filename == "short.cpp":
            job.source.write_bytes(b"//\n")
        if filename == "symlink.cpp":
            job.source.symlink_to("a.cpp")
        jobs.append((job, status))
    with Parent(jobs[0][0], tool) as parent:
        return [compare(parent, job, tool, ref, status) for job, status in jobs]


def negative(root, tool, ref, name):
    flag, header, prefix, reason = NEGATIVES[name]
    setup(root, header)
    flags = ["-O0"] + ([flag] if flag else [])
    target = "custom.o" if name == "custom-target" else None
    first, second = [unit(root, n, flags, PLAIN, prefix, target) for n in ("short.cpp", "second.cpp")]
    with Parent(first, tool) as parent:
        return compare(parent, second, tool, ref, 125, reason)


def trial(root, tool, ref):
    records = {flag: series(root/flag, tool, ref, [flag]) for flag in PROFILES}
    blocked = {name: negative(root/name, tool, ref, name) for name in NEGATIVES}
    return dict(format=1, compiler=compiler(tool), reference=compiler(ref), script=digest(Path(__file__).read_bytes()),
                profiles=records, negative=blocked)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("ref", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    require(not args.out.exists(), "output exists")
    with TemporaryDirectory() as tmp:
        doc = trial(Path(tmp).resolve(), args.tool.absolute(), args.ref.absolute())
    with args.out.open("x") as f:
        json.dump(doc, f, indent=2, sort_keys=True)
        f.write("\n")
    checks = [r for rows in doc["profiles"].values() for r in rows] + list(doc["negative"].values())
    failed = sum("different" in r or "expected" in r for r in checks)
    print(f"{len(checks)} requests, {sum(r['candidate']['status'] == 125 for r in checks)} refused, {failed} unexpected")
    require(not failed, "unexpected experimental outputs")
