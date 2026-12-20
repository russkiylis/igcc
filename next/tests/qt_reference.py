#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recompile the measured Qt objects in place with pristine GNU 16.2 front ends."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
from subprocess import run
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from qt_build import inputs, require, sha
from objects import invocation
import qt_tree


def selected(path, source):
    if not path:
        return None
    reports = [source.with_name("real-gcc-summary.json"), source]
    qt_tree.compare(reports)
    audit = json.loads(path.read_text())
    qt_tree.verify(audit, reports, [json.loads(p.read_text()) for p in reports])
    require(audit["schema"] == 2 and audit["differences"], "need all differing listings")
    return {name: pair[1] for name, pair in audit["differences"].items()}


def verify(result, source, differences=None):
    summary = json.loads(source.read_text())
    require(result["schema"] == 1 and result["summary"] == sha(source)
            and summary["package"]["driver"] == "igcc", "wrong build")
    programs = result["reference"]
    require(set(programs) == {"cc1", "cc1plus"} and
            all(re.fullmatch("[0-9a-f]{64}", h) and summary["package"][key] != h
                for key, h in programs.items()), "no independent reference")
    rows = result["objects"]
    expected = selected(differences, source)
    if expected is not None:
        require(result["audit"] == sha(differences) and
                {name: pair[0] for name, pair in rows.items()} == expected, "wrong subset")
    else:
        require("audit" not in result and len(rows) == summary["timing"]["object_count"], "incomplete tree")
    require(all(key.endswith(".o") and not Path(key).is_absolute() and ".." not in Path(key).parts
                and len(pair) == 2 and all(re.fullmatch("[0-9a-f]{64}", h) for h in pair)
                for key, pair in rows.items()), "incomplete replay")
    changed = [key for key, (a, b) in rows.items() if a != b]
    print("identical to pristine GNU front ends", len(rows) - len(changed), "/", len(rows))
    require(not changed, changed[:8])


def compare(args, source, tmp):
    require(os.geteuid() != 0, "use a regular account")
    root = args.build.resolve()
    directory = root/"real-igcc"
    summary = json.loads(source.read_text())
    env, drivers, ident = inputs(args.tools, "igcc", summary["jobs"])
    db = directory/"compile_commands.json"
    ninja = root/"results/real-igcc.ninja_log"
    require(ident == summary["package"] and sha(db) == summary["database"] and
            sha(ninja) == summary["logs"][".ninja_log"], "changed build")
    ids = [line.split("\t")[3] for line in ninja.read_text().splitlines()[1:]]
    names = sorted(key for key in ids if key.endswith(".o"))
    rows = {row["output"]: row for row in json.loads(db.read_text())}
    require(len(names) == len(set(names)) == summary["timing"]["object_count"], "object set")
    expected = selected(args.differences, source)
    if expected is not None:
        require(set(expected) <= set(names), "unknown object")
        names = sorted(expected)
    reference = {}
    prefix = "-B"+str(tmp)+"/"
    for driver, tool in zip(drivers[:2], ("cc1", "cc1plus")):
        orig = (args.original/tool).resolve(strict=True)
        reference[tool] = sha(orig)
        (tmp/tool).symlink_to(orig)
        p = run([driver, prefix, "-print-prog-name="+tool], capture_output=True, env=env,
                check=True, text=True, cwd=directory)
        require(Path(p.stdout.strip()).samefile(orig), f"failed to select {tool}")

    def replay(item):
        i, name = item
        row = rows[name]
        obj = tmp/(str(i)+".o")
        cmd = invocation(row, directory, obj)
        driver = {"/usr/bin/gcc": drivers[0], "/usr/bin/g++": drivers[1]}[cmd[0]]
        baseline = (directory/name).resolve(strict=True)
        require(baseline.is_relative_to(directory), "unexpected object path")
        result = run([driver, prefix, *cmd[1:]], cwd=directory, env=env, capture_output=True, timeout=600)
        require(result.returncode == 0, (name, result.stderr[-500:]))
        pair = sha(baseline), sha(obj)
        obj.unlink()
        return name, pair

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        matches = {}
        for count, (key, pair) in enumerate(pool.map(replay, enumerate(names)), 1):
            matches[key] = pair
            if count % 100 == 0:
                print(count, "/", len(names), flush=True)
    report = dict(schema=1, summary=sha(source), reference=reference, objects=matches)
    if args.differences:
        report["audit"] = sha(args.differences)
    return report


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    p.add_argument("summary", type=Path)
    p.add_argument("--differences", type=Path,
                   help="recompile all files whose objdump output differed in this qt_tree.py audit")
    p.add_argument("--build", type=Path)
    p.add_argument("--tools", type=Path)
    p.add_argument("--original", type=Path, help="directory containing GNU cc1 and cc1plus")
    p.add_argument("--jobs", type=int, choices=range(1, 17), default=4)
    options = p.parse_args()
    if options.build:
        require(options.original and options.tools and not options.report.exists(), "need a new report")
        with TemporaryDirectory() as temp:
            report = compare(options, options.summary, Path(temp))
        with options.report.open("x") as f:
            f.write(json.dumps(report, sort_keys=True, indent=2)+"\n")
    else:
        report = json.loads(options.report.read_text())
    verify(report, options.summary, options.differences)
