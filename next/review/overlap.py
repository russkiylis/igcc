#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure repeated preprocessor output. No AST, PCH or object reuse takes place."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
from subprocess import run
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"bench/github"))
import quick

require = quick.require
ARCHIVE = "8f462c9d575128205428b5ef922c816bf20774ea8a8b03ba176ab93ea3e33ee0"
MARKER = re.compile(rb'^# [0-9]+ "((?:[^"\\]|\\.)*)"((?: [1-4])*)$')
LEVELS = ("own", "subtree", "definitions", "prefix")


def update(h, tag, value):
    h.update(tag + len(value).to_bytes(8, "big"))
    h.update(value)


def analyze(output, on_body=None, on_visit=None):
    """Stream GCC -E -dD lines. Charge each nonempty body line to exactly one frame."""
    stack = []
    rows = []
    occurrences = Counter()
    definitions = sha256()
    prefix = sha256()
    main = directives = 0
    for line in output:
        marker = MARKER.fullmatch(line.rstrip(b"\r\n")) if line.startswith(b"# ") else None
        if marker:
            path, flags = marker.groups()
            flags = flags.split()
            if b"1" in flags:
                require(b"2" not in flags, "ambiguous include marker")
                tree = sha256()
                update(tree, b"F", path)
                update(tree, b"A", b" ".join(flags))
                name = sha256(path).hexdigest()
                occurrences[name] += 1
                stack.append([name, sha256(), tree, definitions.hexdigest(), prefix.hexdigest(),
                              occurrences[name], 0])
            elif b"2" in flags:
                require(stack, "include stack underflow")
                name, own, tree, macros, start, ordinal, size = stack.pop()
                if on_visit:
                    on_visit(name, ordinal, len(stack))
                if stack:
                    update(stack[-1][2], b"I", tree.digest())
                if size:
                    if on_body:
                        on_body(name, ordinal)
                    rows.append([size, name, own.hexdigest(), tree.hexdigest(), macros, start])
            continue
        if not line.strip():
            continue
        update(prefix, b"P", line)
        macro = line.startswith((b"#define ", b"#undef "))
        if macro:
            directives += 1
            update(definitions, b"D", line)
        if stack:
            update(stack[-1][2], b"D" if macro else b"B", line)
            if not macro:
                stack[-1][-1] += len(line)
                stack[-1][1].update(line)
        elif not macro:
            main += len(line)
    require(not stack, "unterminated include")
    return dict(main=main, directives=directives, rows=rows)


def summarize(units):
    groups = [defaultdict(Counter) for _ in LEVELS]
    total = main = 0
    for unit, report in units.items():
        require(type(report["main"]) is int and report["main"] >= 0 and
                type(report["directives"]) is int and report["directives"] >= 0, "invalid totals")
        main += report["main"]
        for row in report["rows"]:
            require(len(row) == 6 and type(row[0]) is int and row[0] > 0
                    and all(re.fullmatch("[0-9a-f]{64}", n) for n in row[1:]), "bad fingerprint")
            total += row[0]
            for i, group in enumerate(groups):
                group[tuple(row[:i+3])][unit] += row[0]
    # With several occurrences in one TU, keep the maximum multiplicity in any one TU.
    # No saving for a body that appears in only one translation unit.
    stats = {}
    prev = total
    for level, group in zip(LEVELS, groups):
        duplicate = sum(sum(c.values()) - max(c.values()) for c in group.values())
        require(0 <= duplicate <= prev, level)
        prev = duplicate
        stats[level] = dict(groups=len(group), shared_groups=sum(len(c) > 1 for c in group.values()),
                            duplicate_bytes=duplicate)
    return dict(header_bytes=total, main_bytes=main, levels=stats)


def measure(args, root):
    require(os.geteuid() != 0 and quick.digest(args.archive) == ARCHIVE, "unexpected input")
    quick.unpack(args.archive, root)
    compiler = args.compiler.absolute()
    env = quick.environment() | {"IGCC_PIPE": "0"}

    def get(*flags):
        proc = run([compiler, *flags], cwd=root/"real-gcc", env=env, capture_output=True, timeout=300)
        require(proc.returncode == 0, proc.stderr[-500:])
        return proc.stdout

    exe = Path(os.fsdecode(get("-print-prog-name=cc1plus").strip()))
    data = json.loads(quick.LIST.read_text())
    units = {}
    result = dict(schema=1, version=get("-dumpfullversion").strip().decode(), arch=platform.machine(),
                  program=quick.digest(exe), compiler=quick.digest(compiler), inputs=quick.digest(quick.LIST),
                  archive=ARCHIVE, units=units)
    for case, flags, source in quick.compiler_rows(data, quick.BASE/"plans/real-gcc/compile_commands.json"):
        path = source.replace(quick.ORIGINAL, str(root))
        out = get(*quick.rebase_flags(flags, root), "-E", "-dD", path)
        units[case["id"]] = analyze(out.replace(os.fsencode(root), b"<root>").splitlines(keepends=True))
        print(case["id"], len(units[case["id"]]["rows"]), "nonempty includes", flush=True)
    result["summary"] = summarize(units)
    return result


def verify(result, info=None):
    names = [item["id"] for item in json.loads(quick.LIST.read_text())["cases"]]
    require(result["schema"] == 1 and result["version"] == "16.2.0"
            and result["arch"] in ("aarch64", "x86_64")
            and result["inputs"] == quick.digest(quick.LIST) and result["archive"] == ARCHIVE
            and set(result["units"]) == set(names), "unexpected workload")
    if info:
        lines = info.read_text().splitlines()
        require(result["program"]+"  cc1plus" in lines and result["compiler"]+"  igcc" in lines
                and "target "+result["arch"]+"-linux-gnu" in lines, "different package")
    require(all(u["directives"] > 0 for u in result["units"].values()), "expected -dD")
    s = summarize(result["units"])
    require(s == result["summary"] and s["header_bytes"] > 0, "wrong total")
    print("bytes in header bodies", s["header_bytes"], "elsewhere", s["main_bytes"])
    for level, stats in s["levels"].items():
        print(level, stats["shared_groups"], "groups", stats["duplicate_bytes"], "bytes",
              round(100*stats["duplicate_bytes"]/s["header_bytes"], 2), "%")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    p.add_argument("--compiler", type=Path, default=Path("/usr/bin/ig++"))
    p.add_argument("--archive", type=Path)
    p.add_argument("--info", type=Path)
    args = p.parse_args()
    if args.archive:
        require(not args.report.exists(), "use a fresh report")
        with TemporaryDirectory() as tmp:
            data = measure(args, Path(tmp))
        verify(data, args.info)
        with args.report.open("xb") as f:
            f.write(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))
    else:
        verify(json.loads(gzip.decompress(args.report.read_bytes())), args.info)
