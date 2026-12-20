#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Relate GCC's observed macro-use callbacks to the repeated Qt header text."""
from argparse import ArgumentParser
from collections import Counter
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from subprocess import run
from tempfile import TemporaryDirectory

import overlap
from overlap import quick, require, update

PLUGIN = Path(__file__).with_name("macro-reads.cc")


def parse(stream, root, on_visit=None):
    stack = []
    ids = Counter()
    counts = Counter()
    events = {}
    started = False
    while True:
        header = stream.read(5)
        require(len(header) == 5, "incomplete macro trace")
        size = int.from_bytes(header[1:], "little")
        require(size <= 128*1024*1024, "unexpected event size")
        payload = stream.read(size)
        require(len(payload) == size, "short macro record")
        payload = payload.replace(os.fsencode(root), b"<root>")
        tag = header[:1]
        if not started:
            require(tag == b"S" and not payload, "start marker")
            started = True
        elif tag == b"F":
            require(not stack and not payload and not stream.read(1), "incomplete include tree")
            break
        elif tag == b"E":
            require(payload, "missing header path")
            name = sha256(payload).hexdigest()
            ids[name] += 1
            stack.append([(name, ids[name]), sha256(), 0])
        elif tag == b"L":
            require(stack and not payload, "return without include")
            key, digest, n = stack.pop()
            if on_visit:
                on_visit(*key, len(stack))
            events[key] = [digest.hexdigest(), n]
            if stack:
                update(stack[-1][1], b"I", digest.digest())
                stack[-1][-1] += n
        else:
            require(stack and tag in (b"D", b"U", b"B") and payload, "unexpected macro use")
            counts[tag.decode()] += 1
            stack[-1][-1] += 1
            update(stack[-1][1], tag, payload)
    return events, dict(counts)


def collect(a, root, ref):
    require(os.geteuid() != 0 and quick.digest(a.archive) == overlap.ARCHIVE, "wrong inputs")
    quick.unpack(a.archive, root)
    env = quick.environment() | {"IGCC_PIPE": "0"}
    compiler = a.compiler.absolute()
    cwd = root/"real-gcc"

    def execute(*args):
        r = run([compiler, *args], capture_output=True, cwd=cwd, env=env, timeout=300)
        require(r.returncode == 0, r.stderr[-700:])
        return r

    def query(arg):
        return Path(os.fsdecode(execute(arg).stdout.strip()))

    require(quick.digest(compiler) == ref["compiler"] and
            quick.digest(query("-print-prog-name=cc1plus")) == ref["program"], "compiler changed")
    plugin = root/"watch.so"
    execute("-std=c++17", "-O2", "-fPIC", "-fno-rtti", "-shared",
            "-I"+str(query("-print-file-name=plugin")/"include"), PLUGIN, "-o", plugin)
    report = dict(schema=2, plugin=quick.digest(PLUGIN), basis=quick.digest(a.basis), units={})
    manifest = json.loads(quick.LIST.read_text())
    db = quick.BASE/"plans/real-gcc/compile_commands.json"
    for case, opts, source in quick.compiler_rows(manifest, db):
        key = case["id"]
        flags = quick.rebase_flags(opts, root)
        src = source.replace(quick.ORIGINAL, str(root))
        ids, expected, visits = [], [], []
        out = execute(*flags, "-E", "-dD", src).stdout
        observed = overlap.analyze(out.replace(os.fsencode(root), b"<root>").splitlines(keepends=True),
                                   lambda *row: ids.append(row),
                                   lambda *row: expected.append(row))
        require(observed == ref["units"][key], (key, "preprocessor output changed"))
        obj = root/"unit.o"
        trace = root/"trace.bin"
        compile_flags = [*flags, "-c", src, "-o", obj]
        clean = execute(*compile_flags)
        baseline = quick.digest(obj)
        obj.unlink()
        trial = execute("-fplugin="+str(plugin), "-fplugin-arg-watch-out="+str(trace), *compile_flags)
        require(trial.stderr == clean.stderr and trial.stdout == clean.stdout and quick.digest(obj) == baseline,
                (key, "observer changed output", trial.stderr[-330:]))
        obj.unlink()
        with trace.open("rb") as f:
            values, counts = parse(f, root, lambda *row: visits.append(row))
        trace.unlink()
        # Compare every exit, including empty guards. Name, ordinal and depth
        # in exit order determine which invocation each body belongs to.
        require(expected == visits, (key, "header visits diverged", len(expected), len(visits),
                                     next((i for i, pair in enumerate(zip(expected, visits))
                                           if pair[0] != pair[1]), None)))
        report["units"][key] = dict(rows=[values[k] for k in ids], counts=counts, visits=len(visits),
                                     object=baseline,
                                     diagnostics=sha256(trial.stderr).hexdigest())
        print(key, len(ids), "bodies", sum(counts.values()), "callbacks", flush=True)
    return report


def verify(data, basis, ref):
    require(data["schema"] == 2 and data["plugin"] == quick.digest(PLUGIN)
            and data["basis"] == quick.digest(basis) and set(data["units"]) == set(ref["units"]),
            "wrong observer or basis")
    counts = Counter()
    compared = {}
    for key, unit in data["units"].items():
        source = ref["units"][key]
        require(type(unit["visits"]) is int and unit["visits"] >= len(unit["rows"])
                and set(unit["counts"]) <= {"D", "B", "U"}
                and all(type(n) is int and n > 0 for n in unit["counts"].values())
                and all(re.fullmatch("[a-f0-9]{64}", unit[k]) for k in ("object", "diagnostics")),
                "unexpected event counters")
        counts.update(unit["counts"])
        rows = []
        for row, (digest, n) in zip(source["rows"], unit["rows"], strict=True):
            require(re.fullmatch("[a-f0-9]{64}", digest) and type(n) is int and 0 <= n <= sum(unit["counts"].values()),
                    "macro-use digest")
            rows.append(row[:4] + [digest, row[-1]])
        compared[key] = dict(source, rows=rows)
    require(counts["D"] and counts["U"], "missing macro definitions or tests")
    summary = overlap.summarize(compared)
    before = ref["summary"]["levels"]["subtree"]["duplicate_bytes"]
    after = summary["levels"]["definitions"]["duplicate_bytes"]
    require(summary["levels"]["subtree"] == ref["summary"]["levels"]["subtree"], "wrong rows")
    print("defined / undefined / built-in callbacks", counts["D"], counts["U"], counts["B"])
    print("matching subtrees before / after callback filter", before, after,
          round(100*after/summary["header_bytes"], 2), "% of header bytes")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    p.add_argument("basis", type=Path)
    p.add_argument("--info", required=True, type=Path)
    p.add_argument("--compiler", type=Path, default=Path("/usr/bin/ig++"))
    p.add_argument("--archive", type=Path)
    a = p.parse_args()
    ref = json.loads(gzip.decompress(a.basis.read_bytes()))
    overlap.verify(ref, a.info)
    if a.archive:
        require(not a.report.exists(), "use a fresh file")
        with TemporaryDirectory() as folder:
            data = collect(a, Path(folder), ref)
        verify(data, a.basis, ref)
        with a.report.open("xb") as f:
            f.write(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))
    else:
        verify(json.loads(gzip.decompress(a.report.read_bytes())), a.basis, ref)
