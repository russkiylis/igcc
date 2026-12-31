#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare three fresh -S controls and six traced compilations of pinned settings.cpp."""
from argparse import ArgumentParser
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import run_cache as r
from boundary import POISON, digest, require
from driver import TIMEOUT
from snapshot import canonical, private, read

# The benchmark helpers have imported an unrelated bench/github/check.py.
spec = spec_from_file_location("varasm_trace", HERE / "check.py")
trace = module_from_spec(spec)
spec.loader.exec_module(trace)

OPTIONS = "806a5e74970bd2c2c64cab33fb410c6b48008e7a8470247f07fc9770a9be1de9"
SOURCES = dict(A="725c276ca2f20767c2edccedd8eae1d066e92c00de7da34b8c5e0a7ea9706570",
               B="382a458e222d839a6fa2daec39af2c56df976fb71882e5b87af615eba9ea62c2",
               C="e4989cf30bf7bbc449849711e2dee97f3c99c3679c19217a10ab0d7957dee17c")


def accounting(rows, assembly):
    """At -O0 the pinned x86-64 job emits direct labels, with no pool aliases."""
    trees = {r[3]: r[4] for r in rows if r[0] == 3}
    rtl = {r[4] for r in rows if r[0] == 4}
    split = sum(r[0] == 1 for r in rows)
    static = sum(r[0] == 2 for r in rows)
    reserved = set(trees.values()) | rtl
    marked = {trees[r[3]] for r in rows if r[0] == 8} | {r[4] for r in rows if r[0] == 13}
    emitted = [trees[r[3]] if r[0] in (9, 20) else r[4] for r in rows if r[0] in (9, 12, 20)]
    actual = [int(m[1]) for m in re.finditer(rb"^\.LC([0-9]+):[ \t]*$", assembly, re.M)]
    require(not any(r[0] in (15, 16) for r in rows), "unexpected alias at -O0")
    require(emitted == actual and len(actual) == len(marked) and set(actual) == marked
            and marked <= reserved, "LC definition order, marking or reservation mismatch")
    return dict(reserved_total=len(reserved) + split + static, split=split, static=static,
                tree=len(trees), rtl=len(rtl), reserved_lc=len(reserved), marked_lc=len(marked),
                emitted_lc=len(actual), unused_lc=len(reserved - marked),
                first_unused=sorted(reserved - marked)[:12])


def compile_one(job, driver, log=None):
    r.reset(job)
    env = dict(r.ENV)
    if log is not None:
        env["IGCC_VARASM_LOG"] = str(log)
    proc = subprocess.run(job.command(driver, assembly=True), cwd=job.cwd, env=env,
                          stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT)
    require(not proc.returncode and not proc.stdout, "failed -S or unexpected stdout")
    asm, deps = read(job.asm), read(job.dep)
    require(POISON not in asm and b".gch" not in deps, "partial assembly or PCH")
    return asm, deps, proc.stderr


def fingerprint(job, deps):
    paths = r.include_paths(job, deps)
    return digest(canonical([(str(f), r.sha_file(f)) for f in paths]))


def stage(job, tool, out, slot, source):
    job.write(source)
    ordinary = compile_one(job, r.TOOL)
    asm, deps, stderr = ordinary
    require(not stderr, "ordinary compiler diagnostics")
    headers = fingerprint(job, deps)
    log = out / (slot + ".bin")
    again = job.out / (slot + ".repeat")
    for i, path in enumerate((log, again)):
        require(compile_one(job, tool, path) == ordinary, "assembly, dependency or diagnostic mismatch")
        require(job.source.read_bytes() == source, "source changed")
        raw = read(path, trace.LIMIT + 1)
        if i == 0:
            rows = trace.decode(raw)
            counts = accounting(rows, asm)
            first = raw
        else:
            require(raw == first, "non-repeatable trace")
    require(fingerprint(job, deps) == headers, "changed headers")
    return dict(source=digest(source), headers=headers, asm=digest(asm), deps=digest(deps),
                stderr=digest(stderr), trace=digest(first), repeat=digest(raw),
                summary=trace.summary(rows), numbers=counts)


def run(archive, tool, out):
    require(not os.path.lexists(out), "new output directory required")
    control, trial = r.compiler(r.TOOL), r.compiler(tool)
    require(control["target"] == trial["target"] == "x86_64-linux-gnu"
            and control["cc1plus"] != trial["cc1plus"], "compiler identity")
    out.mkdir(mode=0o700)
    private(out)
    work = out / "work"
    work.mkdir(mode=0o700)
    try:
        r.unpack(work, archive)
        jobs, meta = r.group(work, "lua")
        job, = (j for j in jobs if j.source == work / "ide" / r.INPUT)
        inputs = r.versions(job.source.read_bytes())
        require(meta["options"] == OPTIONS and "-O0" in job.flags and
                {k: digest(v) for k, v in inputs.items()} == SOURCES, "job or edits changed")
        profile = dict(control=control, trial=trial, archive=r.prefixes.ARCHIVE_SHA,
                       plan=r.prefixes.PLAN_SHA, options=OPTIONS, env=digest(canonical(r.ENV)),
                       command=digest(canonical(list(map(str, job.command(r.TOOL, assembly=True))))))
        rows = {k: stage(job, tool, out, k, inputs[k]) for k in "ABC"}
        require(len({(row["headers"], row["deps"]) for row in rows.values()}) == 1 and
                len({row["asm"] for row in rows.values()}) == 3, "unexpected edit or dependency set")
        logs = {}
        for k in "ABC":
            raw = read(out / (k + ".bin"), trace.LIMIT + 1)
            require(digest(raw) == rows[k]["trace"], "trace changed after validation")
            logs[k] = trace.decode(raw)
        pairs = {a + b: trace.compare(logs[a], logs[b]) for a, b in ("AC", "AB", "BC")}
        return dict(schema=1, profile=profile, rows=rows, first_difference=pairs)
    finally:
        shutil.rmtree(work)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("driver", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        doc = run(args.archive.absolute(), args.driver.absolute(), args.output.absolute())
        with (args.output / "settings.json").open("xb") as report:
            report.write(canonical(doc))
        print(canonical(dict(numbers={k: doc["rows"][k]["numbers"] for k in "ABC"},
                             AC=doc["first_difference"]["AC"])).decode(), end="")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        message = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        parser.exit(2, f"settings refused: {message}\n")
