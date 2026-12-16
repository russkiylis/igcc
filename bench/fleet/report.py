#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Archive one completed three-way comparison and independently verify the retained logs."""
import argparse
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
import lzma
from pathlib import Path
import re
import sys

if __package__:
    from . import run
else:
    import run

ROOT = Path(__file__).resolve().parents[2] / "releases/0.4.0/fleet"
MACHINES = {"pc": ("x86_64", 10), "x86": ("x86_64", 4), "arm": ("aarch64", 4)}
STAGES = ("configure", "build", "check")
require = run.require


def text(path):
    if not path.exists():
        data = lzma.decompress(path.with_suffix(path.suffix + ".xz").read_bytes())
    else:
        data = path.read_bytes()
    return data.decode("utf-8", errors="surrogateescape")


def checksum(s):
    return sha256(s.encode("utf-8", errors="surrogateescape")).hexdigest()


def collect(folder, project):
    bundle = {"plan": json.loads(text(folder / "plan.json")), "trials": {}}
    for driver in run.TOOLS:
        p = folder / (project + "-" + driver)
        files = ["result.json", "objects.json"] + [s + ext for s in STAGES for ext in (".log", ".time")]
        trial = {n: text(p / n) for n in files}
        require(not list(p.glob("trial-*")), "temporary build still present")
        bundle["trials"][driver] = trial
    return bundle


def check_phase(files, stage, meta, project):
    timing = files[stage + ".time"]
    log = files[stage + ".log"]
    require(checksum(timing) == meta["time_sha256"] and checksum(log) == meta["log_sha256"], "phase SHA")
    require(meta["code"] == 0 and re.search(r"(?m)^\s*Exit status: 0$", timing)
            and "terminated by signal" not in timing, "failed " + stage)
    require(f"/recipes/{project}.sh {stage}\"" in timing, "wrong command")
    seconds = 0.
    for value in re.search(r"Elapsed .*?\): ([0-9.:]+)", timing)[1].split(":"):
        seconds = seconds * 60 + float(value)
    require(0 < meta["seconds"] < 86400 and abs(meta["seconds"] - seconds) < 1., "timer mismatch")
    require(int(re.search(r"Maximum resident set size \(kbytes\): (\d+)", timing)[1])
            == meta["max_rss_kib"], "memory")


def trial(files, project, driver, machine):
    record = json.loads(files["result.json"])
    require(record["state"] == "ok" and record["temp_removed"] is True, "unfinished trial")
    require((record["project"], record["driver"]) == (project, driver), "trial label")
    require((record["arch"], record["jobs"]) == MACHINES[machine], "trial host")
    require(record["archive_sha256"] == run.SOURCES[project]["sha256"], "wrong source")
    recipe = run.HERE / "recipes" / (project + ".sh")
    require(record["recipe_sha256"] == run.digest(recipe), "recipe changed")
    if recipe.with_suffix(".cpp").exists():
        require(record["smoke_sha256"] == run.digest(recipe.with_suffix(".cpp")), "smoke test changed")
    for phase in STAGES:
        check_phase(files, phase, record["phases"][phase], project)
    objects = json.loads(files["objects.json"])
    require(checksum(files["objects.json"]) == record["objects_sha256"], "inventory SHA")
    require(record["objects"] == len(objects) > 5 and
            all(k.endswith(".o") and re.fullmatch(r"[0-9a-f]{64}", h) for k, h in objects.items()), "inventory")
    lines = files["build.log"].splitlines()
    tools = ["/usr/bin/" + n for n in run.TOOLS[driver]]
    counts = Counter(x for x in tools for line in lines if x+" " in line and re.search(r"(?:^|\s)-c(?:\s|$)", line))
    require(set(record["compiler"]) == set(tools) and counts == record["compiler_lines"] and
            sum(counts.values()) > 5, "compiler inventory")
    require(not re.search(r"cmake_pch|\.gch\b|/Unity/unity_| -x (?:c|c\+\+)-header", files["build.log"]), "PCH")
    if project in run.CMAKE:
        require(record["plan"]["drivers"] == counts and record["plan"]["commands"] == sum(counts.values()),
                "incomplete Ninja run")
    build = record["phases"]["build"]
    return dict(seconds=build["seconds"], rss_kib=build["max_rss_kib"], objects=len(objects),
                lines=sum(counts.values()), warnings=record["warnings"]), record, objects


def score(bundle, project, machine):
    plan = bundle["plan"]
    require((plan["arch"], plan["jobs"]) == MACHINES[machine], "host or parallelism mismatch")
    order = [pair[1] for pair in plan["order"] if pair[0] == project]
    require(sorted(order) == sorted(run.TOOLS) and set(bundle["trials"]) == set(order), "expected three trials")
    result = dict(machine=machine, project=project, jobs=plan["jobs"], order=order, trials={})
    records, objects = {}, {}
    end = None
    for driver in order:
        info, rec, objs = trial(bundle["trials"][driver], project, driver, machine)
        start = datetime.fromisoformat(rec["start"])
        require(end is None or start >= end, "overlapping runs")
        end = datetime.fromisoformat(rec["end"])
        require(end >= start, "time order")
        result["trials"][driver] = info
        records[driver], objects[driver] = rec, objs
    gcc, igcc = objects["gcc"], objects["igcc"]
    require(gcc.keys() == igcc.keys(), "GCC and igcc built different object sets")
    if project in run.CMAKE:
        require(records["gcc"]["plan"]["normalized_sha256"] == records["igcc"]["plan"]["normalized_sha256"],
                "GCC and igcc CMake options differ")
    result["identical"] = sum(igcc[k] == v for k, v in gcc.items())
    result["same_clang_set"] = objects["clang"].keys() == gcc.keys()
    return result


def store(folder, project, machine):
    bundle = collect(folder, project)
    row = score(bundle, project, machine)
    data = json.dumps(bundle, sort_keys=True, ensure_ascii=True).encode()
    require(not re.search(rb"/(?:Users|home)/|192\.168\.\d+\.\d+|BEGIN [A-Z ]{0,32}PRIVATE KEY|gh[pousr]_[A-Za-z0-9]{24}", data),
            "review non-public paths before exporting")
    dest = ROOT / machine / (project + ".json.xz")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        require(lzma.decompress(dest.read_bytes()) == data, "different run already archived")
    else:
        with dest.open("xb") as f:
            f.write(lzma.compress(data, preset=3))
    print(machine, project, {k: v["seconds"] for k, v in row["trials"].items()})


def generate(root):
    rows = []
    for project in run.SOURCES:
        for machine in MACHINES:
            path = root / machine / (project + ".json.xz")
            if path.is_file():
                bundle = json.loads(lzma.decompress(path.read_bytes()))
                rows.append(score(bundle, project, machine))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--collect", type=Path, help="directory with plan.json and per-run subdirectories")
    ap.add_argument("--machine", choices=MACHINES)
    ap.add_argument("--project", choices=run.SOURCES, action="append")
    ap.add_argument("--complete", action="store_true")
    opts = ap.parse_args()
    if opts.collect:
        require(opts.project and opts.machine, "select machine and completed projects")
        for project in opts.project:
            store(opts.collect, project, opts.machine)
    rows = generate(ROOT)
    require(rows, "no complete triples")
    summary = ROOT / "summary.json"
    if opts.collect:
        run.save(summary, dict(rows=rows))
    require(json.loads(summary.read_text()) == dict(rows=rows), "stale summary")
    total = len(run.SOURCES) * len(MACHINES)
    print("Verified", len(rows)*3, "/", total*3, "clean builds with smoke tests")
    if opts.complete:
        require(len(rows) == total, "incomplete matrix")


if __name__ == "__main__":
    main()
