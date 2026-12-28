#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile real unaltered Qt Creator .cpp/.h pairs with a shared second include."""
from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory

import opportunities as scan
sys.path.insert(0, str(scan.HERE.parent/"siblings"))
from creator import Job, compiler, digest, measure, prefixes, require, signatures, unpack

TARGETS = {
    "utils": ("src/libs/utils", "utils_global.h", 79),
    "sdk": ("src/tools/sdktool", "operation.h", 17),
    "cpp": ("src/libs/3rdparty/cplusplus", "CPlusPlusForwardDeclarations.h", 20),
}


def group(root, name, cap):
    folder, shared, expected = TARGETS[name]
    paths = [(p, f) for p, f in prefixes.commands()[1] if p.startswith(folder+"/")]

    def read(leaf):
        path = root/"ide"/leaf
        if not path.is_file():
            return b""
        with path.open("rb") as f:
            return f.read(8193)

    candidates = scan.find_groups(paths, read)
    selected, = [key for key, values in candidates.items()
                 if key[0] == folder and key[4] == shared and len(values) == expected]
    args = selected[1]
    require(args[0] == "/usr/bin/g++" and not any(s.startswith(("-g", "-Wa,", "-o", "-fplugin",
            "-save-temps")) for s in args[1:]), "unsupported options")
    flags = [arg.replace(prefixes.WORK, str(root)+"/") for arg in args[1:]]
    inputs = candidates[selected]
    require(2 <= cap <= expected, "invalid sample")
    jobs = []
    files = []
    for path, cut in inputs[:cap]:
        source = root/"ide"/path
        jobs.append(Job(root/"ide-gcc", source, root, flags, cut,
                        "CMakeFiles/sample.dir/" + source.name + ".o"))
        files.append(dict(file=source.name, source=digest(source.read_bytes()),
                          header=digest(source.with_suffix(".h").read_bytes()), cut=cut))
    meta = dict(size=expected, prefix=digest(selected[3]), header=shared,
                inner_cut=len(selected[3]), options=digest(b"\0".join(s.encode() for s in args)), files=files)
    return jobs, meta


def trial(root, name, cap, tool, ref, rounds):
    jobs, meta = group(root, name, cap)
    doc = dict(format=1, group=name, count=cap, compiler=compiler(tool), reference=compiler(ref),
               jobs=1, pch=False, unity=False, archive=prefixes.ARCHIVE_SHA, plan=prefixes.PLAN_SHA,
               meta=meta, rounds=[])
    for i in range(rounds):
        order = ["family", "direct"] if i % 2 else ["direct", "family"]
        row = dict(order=order)
        for side in order:
            row[side] = measure(jobs, tool, side)
        doc["rounds"].append(row)
        for a, b in zip(signatures(row["direct"]), signatures(row["family"])):
            if a != b:
                print(a["file"], "differ:", [k for k in a if a[k] != b[k]], flush=True)
        require(signatures(row["direct"]) == signatures(row["family"]), "different objects")
    a, b = (median(r[side]["ns"] for r in doc["rounds"]) for side in ("direct", "family"))
    print(f"{name} {cap}: {a/1e9:.3f} -> {b/1e9:.3f}, {a/b:.3f}x", flush=True)
    doc["released"] = measure(jobs, ref, "released")
    for r in doc["rounds"]:
        require(signatures(r["direct"]) == signatures(doc["released"]), "release mismatch")
    return doc


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("ref", type=Path)
    cli.add_argument("archive", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--group", choices=TARGETS, required=True)
    cli.add_argument("--count", type=int, default=4)
    cli.add_argument("--rounds", type=int, choices=(1, 2, 4, 6), default=1)
    args = cli.parse_args()
    require(not args.out.exists(), "output exists")
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        unpack(root, args.archive)
        data = trial(root, args.group, args.count, args.tool.absolute(), args.ref.absolute(), args.rounds)
        with args.out.open("x") as out:
            json.dump(data, out, indent=2, sort_keys=True)
            out.write("\n")
