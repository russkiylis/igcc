#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure clean sdktool builds using unmodified GCC 16.2, released igcc and igcc-lab."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import shlex
import shutil
from statistics import median
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"experiments/nested"))
from sdktool import compare, compiler, digest, extract, once, prefixes, query, require

PLAIN = "23ee99bd47606689a0737c70b8a590d880ac1ce1cdb1af6da93821515998b331"
RELEASE = Path("/usr/lib/igcc/toolchains/16/bin/g++")
LAB = Path("/usr/lib/igcc-lab/nested")
SYSTEM = {"gcc14": Path("/usr/bin/g++-14"), "clang19": Path("/usr/bin/clang++-19")}
# A balanced Latin square. Each engine occupies each position exactly once.
ORDER = [
    ["plain", "release", "shared", "direct"],
    ["release", "direct", "plain", "shared"],
    ["direct", "shared", "release", "plain"],
    ["shared", "plain", "direct", "release"],
]


def normalized(folder):
    plan = json.loads((folder/"compile_commands.json").read_bytes())
    flags = {}
    for r in plan:
        args = shlex.split(r["command"])
        require(r["output"] not in flags and "-O0" in args and "-g0" in args
                and not any(a.startswith(("-flto", "-fpch")) or "cmake_pch" in a for a in args), "options")
        # Compiler launcher is in the build rules, not in CMake's compile_commands.json.
        flags[r["output"]] = tuple(args[1:])
    require(len(flags) == 25, "unexpected object list")
    return flags


def show(rows):
    times = {name: median(row[name]["ns"] for row in rows)/1e9 for name in rows[0]["order"]}
    print("medians", {k: round(v, 3) for k, v in times.items()}, flush=True)
    return times


def baseline(root, source):
    need = source/"cc1plus"
    require(digest(need.read_bytes()) == PLAIN, "wrong original GCC compiler")
    dest = root/"plain"
    dest.mkdir()
    shutil.copy2(need, dest/"cc1plus")
    wrapper = dest/"g++"
    wrapper.write_text(f'#!/bin/sh\nexec {RELEASE} -B"{dest}/" "$@"\n')
    wrapper.chmod(0o700)
    require(compiler(wrapper)["cc1plus"] == PLAIN, "baseline lookup")
    return wrapper


def measure(root, archive, source, secondary):
    src = extract(root, archive)
    if secondary:
        tools = SYSTEM
        order = [list(SYSTEM), list(SYSTEM)[::-1]]
        variants = {k: dict(version=query(root, t, "--version").splitlines()[0],
                            binary=digest(t.read_bytes())) for k, t in tools.items()}
    else:
        tools = dict(plain=baseline(root, source), release=RELEASE, direct=LAB, shared=LAB)
        order = ORDER
        variants = {name: compiler(t) for name, t in tools.items()}
    data = dict(format=1, archive=prefixes.ARCHIVE_SHA, jobs=2, pch=False, unity=False, variants=variants,
                pairs=[], harness=digest(Path(__file__).read_bytes()), sdk=digest((HERE.parent/
                "experiments/nested/sdktool.py").read_bytes()))
    plan, controls = {}, {}
    for i, names in enumerate(order):
        row = dict(order=names)
        for name in names:
            label = f"{i}-{name}"
            role = "family" if name == "shared" else name
            sample, _ = once(root, src, tools[name], role, label)
            opts = normalized(root/label)
            key = name if secondary else "gcc16"
            require(opts == plan.setdefault(key, opts), "flags drift")
            compare(controls.setdefault(key, sample), sample)
            row[name] = sample
            shutil.rmtree(root/label)
        data["pairs"].append(row)
    data["options"] = {k: digest(json.dumps(v, sort_keys=True).replace(str(root), "<ROOT>").encode())
                       for k, v in plan.items()}
    show(data["pairs"])
    return data


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("output", type=Path)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--plain", type=Path, help="directory of the checked vanilla GCC 16.2 cc1plus")
    group.add_argument("--other", action="store_true", help="additional GCC 14 and Clang 19 timings")
    args = cli.parse_args()
    require(not args.output.exists(), "output already exists")
    with TemporaryDirectory() as tmp:
        doc = measure(Path(tmp).resolve(), args.archive.absolute(), args.plain, args.other)
    with args.output.open("x") as f:
        json.dump(doc, f, indent=2, sort_keys=True)
        f.write("\n")
