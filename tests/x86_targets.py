#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run both GCC i386.exp drivers on Debian x86-64 and compare all outcomes."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re

import compare_runs
import reference
import selected

GROUPS = {"c": ("gcc", "i386.exp"), "cxx": ("g++", "i386.exp")}
MIN_FILES = {"c": 8000, "cxx": 160}
SUITE = {"files": 101854, "sha256": "90a17ea70010f4f6d26f554e9fde02f98c2ed6b88be06957b03ec1786ef93650"}
MODES = ("stock", "candidate")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def configure():
    selected.GROUPS = compare_runs.GROUPS = reference.FAMILIES["x86"] = GROUPS


def run(src, root):
    manifest = reference.fingerprint(src)
    require(manifest["architecture"] == "x86_64" and manifest["testsuite"] == SUITE, "wrong GCC source")
    configure()
    root.mkdir(parents=True)
    reports = root / "reports"
    reports.mkdir()
    env = dict(os.environ, CCACHE_DISABLE="1", LC_ALL="C")
    env.pop("IGCC_BINDIR", None)
    tasks = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for mode in MODES:
            dest = root / mode
            dest.mkdir()
            for group in GROUPS:
                tasks[mode, group] = pool.submit(selected.run, group, src, dest,
                                                 dict(env, BASELINE=str(int(mode == "stock"))))
    reference.check_tools(root/"stock", "x86", manifest["tools"])
    tools = reference.check_candidate(root/"candidate", "x86", manifest["tools"])
    report = dict(inputs=manifest, candidate=tools, script=reference.sha(Path(__file__)), outcomes={})
    for mode in MODES:
        path = reports / (mode + ".tsv.gz")
        exported = compare_runs.export(root/mode, path)
        require(compare_runs.load_records(path) == exported, "export lost records")
        report["outcomes"][mode] = dict(sha256=reference.sha(path), counts=reference.summarize(exported),
                                         status={key: tasks[mode, key].result() for key in GROUPS})
    (reports/"x86.json").write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    verify(reports)


def verify(folder, hashes=None):
    configure()
    report = json.loads((folder/"x86.json").read_text())
    require(report["script"] == reference.sha(Path(__file__)), "runner changed")
    inputs = report["inputs"]
    require(inputs["architecture"] == "x86_64" and inputs["testsuite"] == SUITE, "unrelated inputs")
    require(inputs["scripts"] == {k: reference.sha(reference.HERE/k) for k in reference.SCRIPTS}, "test scripts")
    binaries = {Path(p).name: v for p, v in report["candidate"].items()}
    require(set(binaries) == {"cc1", "cc1plus", "igcc", "ig++"} and
            all(re.fullmatch("[0-9a-f]{64}", v) and v not in inputs["tools"].values()
                for v in binaries.values()), "invalid candidate")
    if hashes:
        lines = hashes.read_text().splitlines()[:2]
        require([s[66:] for s in lines] == ["cc1", "cc1plus"], "missing compiler checksums")
        for line in lines:
            digest, name = line.split()
            require(binaries[name] == digest, "unexpected installed compiler")
    runs = {}
    for mode in MODES:
        path = folder / (mode + ".tsv.gz")
        outcomes = report["outcomes"][mode]
        runs[mode] = compare_runs.load_records(path)
        require(reference.sha(path) == outcomes["sha256"] and
                reference.summarize(runs[mode]) == outcomes["counts"], "changed outcome records")
        require(set(outcomes["status"]) == set(GROUPS) and all(code in (0, 1)
                for code in outcomes["status"].values()), "unexpected exit status")
    left, right = runs.values()
    for group, (driver, _) in GROUPS.items():
        a, b = left[group], right[group]
        files = {r.split()[1] for r in a if r.startswith(b"PASS: " + driver.encode() + b".target/i386/")}
        require(len(files) >= MIN_FILES[group], f"{group} incomplete ({len(files)} sources)")
        print(group, len(files), "files with PASS,", reference.summarize({group: a}),
              "missing", (a-b).total(), "added", (b-a).total())
    require(left == right and report["outcomes"]["stock"]["status"] == report["outcomes"]["candidate"]["status"],
            "different GCC target outcomes")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new run directory or exported reports")
    parser.add_argument("--run", type=Path, help="source root containing gcc/testsuite")
    parser.add_argument("--hashes", type=Path, help="published cc1 and cc1plus checksums")
    args = parser.parse_args()
    if args.run:
        run(args.run.resolve(strict=True), args.directory.resolve())
    else:
        verify(args.directory, args.hashes)
