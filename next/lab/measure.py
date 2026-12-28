# SPDX-License-Identifier: GPL-3.0-or-later
"""Run one group in scratch space. Never install a trial output in the user's build."""
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

from plan import MAX_SOURCE, need, regular

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE if (HERE/"driver.py").is_file() else HERE.parent/"experiments/resume"))
from driver import Job, Parent, compiler, digest

REFERENCE = Path("/usr/lib/igcc/toolchains/16/bin/g++")
SYSTEM = Path("/usr/bin/g++")


def snapshot(units, mode):
    return [digest(regular(p, MAX_SOURCE)) for u in units for p in
            ((u.path, u.path.with_suffix(".h")) if mode == "nested" else (u.path,))]


def check_product(p, j, stage):
    if p.status or not p.obj or not p.deps:
        err = digest(p.diagnostics)
        raise ValueError(f"{stage} failed for {j.source.name}, status {p.status}, stderr SHA256 {err}")
    need(p.deps.startswith(j.target.encode()+b":") and b".gch" not in p.deps, "unsupported dependencies")
    return dict(ns=p.elapsed, size=len(p.obj), **p.signatures())


def compare_rows(control, trial, stage):
    need(len(control) == len(trial), "missing compilation")
    for i, (ref, value) in enumerate(zip(control, trial)):
        for field in ("status", "obj", "size", "deps", "stderr"):
            if ref[field] != value[field]:
                raise ValueError(f"mismatch in {stage}, source #{i+1}, {field} "
                                 f"{ref[field]} vs {value[field]}. Discarding all results.")


def run_direct(jobs, tool, stage):
    start = monotonic_ns()
    rows = [check_product(j.direct(tool), j, stage) for j in jobs]
    return dict(ns=monotonic_ns()-start, rows=rows)


def run_shared(jobs, tool):
    start = monotonic_ns()
    parent = Parent(jobs[0], tool)
    try:
        parent.__enter__()
    except ValueError as exc:
        # Some first includes do not end at a legal checkpoint. Do not
        # turn crashes, stalls or a broken driver into successful trials.
        need("igcc-resume:" in str(exc), "could not initialize checkpoint")
        failed = monotonic_ns()-start
        direct = run_direct(jobs, tool, "fallback")
        return dict(ns=monotonic_ns()-start, rows=direct["rows"], setup_refused_ns=failed,
                    refusals=len(jobs))
    try:
        data = dict(rows=[], tokens=parent.tokens, setup_ns=parent.setup_ns,
                    parent_rss_kib=parent.rss_kib, refusals=0)
        for j in jobs:
            name = j.source.name.encode("ascii")
            packet = b"s" + bytes([len(name)]) + name
            need(parent.proc.stdin.write(packet) == len(packet), "incomplete sibling request")
            p = parent.compile()
            if p.status == 125:
                need(p.obj is None and p.deps is None and b"igcc-resume:" in p.diagnostics, "unsafe refusal")
                item = check_product(j.direct(tool), j, "fallback")
                item.update(refused_ns=p.elapsed, refusal=digest(p.diagnostics))
                data["refusals"] += 1
            else:
                item = check_product(p, j, "shared")
                item.update(frontend_ns=p.detail["frontend_ns"], assemble_ns=p.detail["assemble_ns"],
                            child_rss_kib=p.detail["maxrss_kib"])
            data["rows"].append(item)
    except BaseException:
        parent.close(force=True)
        raise
    parent.close()
    data["ns"] = monotonic_ns()-start
    return data


def bench(group, limit, pairs, system=False, *, binary_dir=HERE):
    need(group.mode in ("literal", "nested") and 2 <= limit <= 64 and 1 <= pairs <= 8, "benchmark range")
    units = group.units[:limit]
    need(len(units) >= 2, "need two independent files")
    tool = binary_dir/("nested" if group.mode == "nested" else "cxx")
    for file in (tool, REFERENCE):
        need(file.is_file() and os.access(file, os.X_OK), "install the matching igcc and igcc-lab packages")
    before = snapshot(units, group.mode)
    info = compiler(tool)
    base = compiler(REFERENCE)
    need(info["target"] == base["target"] == "x86_64-linux-gnu" and info != base, "compiler identity")
    doc = dict(format=1, mode=group.mode, id=group.key, files=len(units), jobs=1, pairs=[],
               compiler=info, reference=base, source_sha256=before)
    with TemporaryDirectory(prefix="igcc-") as temp:
        jobs = [Job(u.cwd, u.path, Path(temp).resolve(), list(u.options), u.cut, "sample/"+u.path.name+".o")
                for u in units]
        for i in range(pairs):
            order = ["shared", "direct"] if i % 2 else ["direct", "shared"]
            row = dict(order=order)
            for side in order:
                row[side] = run_shared(jobs, tool) if side == "shared" else run_direct(jobs, tool, side)
            compare_rows(row["direct"]["rows"], row["shared"]["rows"], "shared")
            doc["pairs"].append(row)
        doc["released"] = run_direct(jobs, REFERENCE, "released")
        for row in doc["pairs"]:
            compare_rows(doc["released"]["rows"], row["direct"]["rows"], "released")
        if system:
            need(SYSTEM.is_file(), "/usr/bin/g++ is unavailable")
            # A different GCC version is a separate timing, never a byte oracle.
            version = subprocess.run([SYSTEM, "-dumpfullversion"], check=True, cwd=temp, timeout=10,
                                     env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
                                     capture_output=True, text=True).stdout.strip()
            doc["system"] = dict(version=version, **run_direct(jobs, SYSTEM, "system"))
    need(before == snapshot(units, group.mode), "sources changed while benchmarking")
    a, b = (median(r[side]["ns"] for r in doc["pairs"]) for side in ("direct", "shared"))
    doc.update(direct_ns=a, shared_ns=b, ratio=a/b,
               refusals=sum(r["shared"]["refusals"] for r in doc["pairs"]))
    return doc
