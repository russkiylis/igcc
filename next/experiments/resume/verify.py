#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recompute the edit measurements and check raw differential evidence offline."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

import build_test
import cases
import matrix
import probe
import screen
from driver import digest, require

HERE = Path(__file__).resolve().parent
ROOT = cases.ROOT
RESULTS = HERE/"results"
EMPTY = digest(b"")


def sha(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def positive(n):
    return type(n) is int and n > 0


def load(path):
    with (gzip.open(path, "rt") if path.suffix == ".gz" else path.open()) as f:
        return json.load(f)


def fields(row):
    return {key: row[key] for key in ("obj", "deps", "status", "stderr")}


def compare(row, ok, ref=False):
    direct = fields(row["direct"])
    require(direct == fields(row["resume"]) and (not ref or direct == fields(row["reference"])),
            "mismatched evidence")
    require(sha(row["source"]) and sha(direct["stderr"]), "source or diagnostics")
    if ok:
        require(direct["status"] == 0 and sha(direct["obj"]) and sha(direct["deps"]), "positive case")
    else:
        require(direct["status"] == 1 and direct["obj"] is None
                and direct["stderr"] != EMPTY and (direct["deps"] is None or sha(direct["deps"])),
                "negative case")


def qt_reference():
    ref = load(ROOT/"next/review/qt6-ryzen.json")
    require(ref["archive_sha256"] == cases.ARCHIVE, "different corpus")
    trial = next(r for r in ref["runs"] if r["side"] == "candidate")
    return ref["drivers"]["candidate"]["cc1plus_sha256"], {
        v["id"]: v["object_sha256"] for v in trial["samples"]
    }


def verify_times(d, expected, originals, archive=None):
    require(d["format"] == 1 and d["version"] == "16.2.0" and d["archive"] == cases.ARCHIVE
            and d["scripts"] == screen.fingerprints() and d["skipped"] == cases.SKIP
            and d["pch"] is False and d["object_cache"] is False, "screen identity")
    require(d["reference"] == {"target": "x86_64-linux-gnu", "cc1plus": expected}
            and d["compiler"]["target"] == "x86_64-linux-gnu"
            and sha(d["compiler"]["cc1plus"]) and d["compiler"] != d["reference"], "binaries")
    rounds = d["rounds"]
    require(rounds in (4, 6, 8) and [r["case"] for r in d["records"]] == list(screen.NAMES), "screen set")
    records = {r["case"]: r for r in d["records"]}
    for key, record in records.items():
        require(sha(record["prefix"]) and all(positive(record[k]) for k in
                ("cut", "rss_kib", "tokens", "setup_ns", "assembly_prefix")), "prefix identity")
        rows = record["runs"]
        require(len(rows) == len({r["source"] for r in rows})
                == len({r["direct"]["obj"] for r in rows}) == 1+rounds, "stale objects")
        if key != "cpp":
            require(rows[0]["direct"]["obj"] == originals[key], "initial Qt object")
        for i, r in enumerate(rows):
            require(r["revision"] == i and r["order"] == screen.order(i), "edit order")
            compare(r, True, ref=True)
            x = r["resume"]
            require(all(positive(r[tag]["ns"]) for tag in ("direct", "resume", "reference"))
                    and all(positive(x[k]) for k in ("frontend_ns", "assemble_ns", "maxrss_kib", "minor_faults"))
                    and x["ns"] == x["frontend_ns"] + x["assemble_ns"], "clock")
            if key == "cpp":
                require(r["returncode"] == 2 * (7 + i) + 3, "runtime")
        screen.show(record)
    # The Qt tarball itself is optional and is never shipped with this repository.
    with TemporaryDirectory() as tmp:
        for key, job, version in cases.inputs(Path(tmp).resolve(), list(records) if archive else ["cpp"], archive):
            require(job.cut == records[key]["cut"] and digest(version(0)[:job.cut]) == records[key]["prefix"],
                    "prefix bytes")
            for i, r in enumerate(records[key]["runs"]):
                require(r["source"] == digest(version(i)), "edit bytes")
    groups = {tag: [sum(records[key]["runs"][j][tag]["ns"] for key in cases.EDITS)
                    for j in range(rounds+1)] for tag in ("direct", "resume", "reference")}
    a, b = [median(groups[tag][1:]) for tag in ("direct", "resume")]
    setup = sum(records[key]["setup_ns"] for key in cases.EDITS)
    series = sum(groups["direct"]) / (sum(groups["resume"]) + setup)
    print(f"Qt sum per revision: {a/1e9:.3f} -> {b/1e9:.3f} s, {a/b:.3f}x. Including first: {series:.3f}x")


def verify_matrix(d):
    require(d["format"] == 1 and d["scripts"] == screen.fingerprints()
            and d["inputs"] == matrix.dialects.inputs()
            and d["matrix"] == digest(Path(matrix.__file__).read_bytes()), "matrix scripts")
    require([r["level"] for r in d["edges"]] == ["-O0", "-O0 -g", "-Og -g", "-O2"], "opt levels")
    names = [*matrix.EDGES, "prefix", "short", "limit", "after-refusal"]
    for record in d["edges"]:
        rows = record["rows"]
        require([r["name"] for r in rows] == names, "incomplete edge tests")
        for row in rows:
            name = row["name"]
            if name in ("prefix", "short", "limit"):
                signature = row["resume"]
                require(signature["status"] == 125 and signature["obj"] is None
                        and signature["stderr"] != EMPTY and sha(signature["stderr"]), "missing refusal")
            else:
                compare(row, name not in matrix.ERRORS)
                src = matrix.PREFIX + matrix.EDGES["simple" if name == "after-refusal" else name]
                require(row["source"] == digest(src), "edge input")
        require(rows[0]["resume"] == rows[-1]["resume"], "changed after rejected request")
    require([r["mode"] for r in d["dialects"]] == list(matrix.DIALECTS), "dialects")
    for case in d["dialects"]:
        _, lang, strict = matrix.DIALECTS[case["mode"]]
        require(case["run"] == f"{lang} {int(strict)} 42 igcc", "runtime output")
        rows = case["rows"]
        require([r["name"] for r in rows] == ["original", "edit", "error", "recovery"], "edits")
        for row in rows:
            compare(row, row["name"] != "error")
        require(rows[0]["resume"] == rows[-1]["resume"]
                and rows[1]["resume"]["obj"] != rows[0]["resume"]["obj"], "recovery")
    print(len(d["dialects"]), "dialect configurations and", len(names)*len(d["edges"]), "edge requests")


def verify_probes(d):
    require(d["script"] == digest(Path(probe.__file__).read_bytes())
            and [(r["level"], r["name"]) for r in d["rows"]] ==
            [(level, case) for level in ("-O0", "-O2") for case in probe.TRIALS], "probe set")
    accepted = 0
    for row in d["rows"]:
        require(row["direct"]["status"] == 0 and sha(row["direct"]["obj"]) and "different" not in row,
                "control")
        if row.get("match"):
            require(row["direct"] == row["resume"] and "reject" not in row, "identity")
            accepted += 1
        else:
            require(row["reject"] == "preparation" and "resume" not in row
                    or row["reject"] == "request" and row["resume"]["status"] == 125
                    and row["resume"]["obj"] is None, "refusal")
        if row["name"] in ("pragma-opt", "pragma-macro", "push-only", "diagnostic-order"):
            require("reject" in row, "known unsafe split")
        if row["name"] in ("normal", "warning", "template", "has-include"):
            require(row.get("match"), "lost safe control")
    print("boundary probes:", accepted, "matches,", len(d["rows"]) - accepted, "refusals")


def verify_build(d):
    n = d["rounds"]
    require(d["format"] == 1 and d["jobs"] == 2 and n in (4, 6, 8, 12) and d["units"] == 9
            and d["pch"] is False and d["unity"] is False, "build settings")
    require([s["action"] for s in d["steps"]] == build_test.phases(n), "build sequence")
    with TemporaryDirectory() as tmp:
        project = build_test.fixture.Project(Path(tmp)/"project", "qt", d["units"])
        require(project.create() == d["fixture"], "wrong fixture")
        for i, s in enumerate(d["steps"]):
            action = s["action"]
            require(s["order"] == (["resume", "direct"] if i % 2 else ["direct", "resume"])
                    and s["serial"] == i+1, "order")
            project.edit(action, s["serial"])
            a, b = s["direct"], s["resume"]
            require(all(positive(x["ns"]) for x in (a, b)) and all(a[k] == b[k] for k in
                    ("obj", "result", "dependencies", "dependency_hash")) and sha(a["obj"])
                    and a["result"] == str(project.expected()) and a["dependencies"] > 100
                    and sha(a["dependency_hash"]), "Qt build")
            tags = {"initial": ["start"], "idle": [], "private": ["replace"]}.get(action, ["reuse"])
            require([e["action"] for e in s["events"]] == tags, "invalidation")
            for event in s["events"]:
                require(event["obj"] == b["obj"] and
                        0 < event["compile_ns"] == event["frontend_ns"] + event["assemble_ns"] <= b["ns"],
                        "CMake timing")
                if tags != ["reuse"]:
                    require(positive(event["setup_ns"]) and positive(event["rss_kib"]), "missing setup")
    edits = d["steps"][2:n+2]
    require(len({s["direct"]["obj"] for s in edits}) == n, "same object after different edits")
    a, b = [median(s[side]["ns"] for s in edits) for side in ("direct", "resume")]
    print(f"cmake --build: {a/1e6:.1f} -> {b/1e6:.1f} ms, {a/b:.3f}x")


def verify_identity(root, source):
    identity = load(root/"identity.json")
    require(identity["cpus_allowed"] == 2 and identity["bolt"] is False
            and identity["cmake_scripts"] == {n: digest((HERE/n).read_bytes()) for n in
                                               ("build_test.py", "launch.py")}, "build identity")
    require(identity["reports"] == {f"{name}.json.gz": digest(gzip.decompress(
            (root/f"{name}.json.gz").read_bytes())) for name in ("cmake", "probes", "matrix", "edits")},
            "raw reports")
    ids = identity["build"]
    require(set(ids) == {"cc1plus", "parser.cc", "lex.cc", "compiler.profdata"}
            and all(sha(val) for val in ids.values()) and sha(identity["baseline_native"]),
            "native sources")
    if source:
        from generate import generate
        with TemporaryDirectory() as tmp:
            generate(source, Path(tmp), "resume")
            for file in ("parser.cc", "lex.cc"):
                require(digest((Path(tmp)/file).read_bytes()) == ids[file], "generated unit")
    return ids["cc1plus"]


def verify(root, archive=None, source=None):
    screen_data, matrix_data, probes, builds = (load(root/(k+".json.gz")) for k in
                                                  ("edits", "matrix", "probes", "cmake"))
    require(screen_data["compiler"] == probes["compiler"] == matrix_data["compiler"] == builds["tool"]
            and screen_data["reference"] == probes["reference"] == matrix_data["reference"], "tool identity")
    if root.resolve() == RESULTS.resolve() or (root/"identity.json").exists():
        require(verify_identity(root, source) == screen_data["compiler"]["cc1plus"], "program digest")
    verify_times(screen_data, *qt_reference(), archive)
    verify_matrix(matrix_data)
    verify_probes(probes)
    verify_build(builds)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=RESULTS)
    cli.add_argument("--archive", type=Path)
    cli.add_argument("--source", type=Path, help="optional patched src-igcc tree")
    args = cli.parse_args()
    verify(args.root, args.archive, args.source)
