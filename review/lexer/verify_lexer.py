#!/usr/bin/env python3
"""Validate saved lexer measurements and the GCC JSON warnings, without rebuilding GCC."""
import gzip
import json
from pathlib import Path
import statistics
import sys
import tempfile

import bidi
from check_patch import BIDI, HERE, LEX, PATCH, digest

DATA = HERE / "data"
REVIEW = HERE.parent
sys.path.insert(0, str(REVIEW / "scopes"))
from screen import PROJECTS, screen


def require(ok, label):
    if not ok:
        raise ValueError(label)


def read(file):
    return json.loads(file.read_text())


def builds():
    base = read(REVIEW / "types/data/build-dev-skip.json")
    scope = REVIEW.parent / "patches/skip-namespace.patch"
    require(base["patches"] == [[scope.name, digest(scope)]], "unexpected control patch")
    ids = [base["cc1plus"][1]]
    for name, patch in (("build.json", PATCH), ("build-bidi.json", BIDI)):
        log = read(DATA / name)
        require(log["patches"] == base["patches"] + [[patch.name, digest(patch)]], name + " patch")
        require(log["profile"] is None and log["review_checking"] == "release", name + " settings")
        require(log["changed"]["cp/name-lookup.o"] == base["changed"]["cp/name-lookup.o"], name + " scope")
        for obj in ("libcpp/lex.o", "../libcpp/libcpp.a", "cc1plus-checksum.o"):
            require(len(set(log["changed"][obj])) == 2, name + " " + obj)
        require(log["cc1plus"][0] == base["cc1plus"][0], name + " source build")
        ids.append(log["cc1plus"][1])
    require(len(set(ids)) == 3, "expected three independent compilers")
    return ids


def timing(base, candidate):
    samples = read(DATA / "dev-lex.json")
    require(samples["frontends"] == {"dev-skip": base, "dev-lex": candidate}, "timed compilers")
    require(samples["rounds"] == 6 and samples["machine"] == "aarch64", "timed environment")
    selection = screen(samples, {(name, "syntax") for name in PROJECTS},
                       reference=read(REVIEW / "types/data/time-dev-aacheck.json"))
    metrics = selection["metrics"]
    require(not selection["advance"] and metrics["wins"] == 10 and metrics["runs"] == 24,
            "The screening decision changed")
    print("cc1plus wall %+0.3f%%, CPU %+0.3f%%, wins %d/%d" %
          ((metrics["wall"]-1)*100, (metrics["cpu"]-1)*100, metrics["wins"], metrics["runs"]))


def check_bidi(base, fixed, native):
    gcc = read(DATA / "bidi.json")
    require(gcc["before"]["cc1plus"] == base and gcc["after"]["cc1plus"] == fixed, "bidi compilers")
    with tempfile.TemporaryDirectory() as temp:
        for mode in ("unpaired", "any", "invalid"):
            _, lines, rows = bidi.prepare(Path(temp), mode)
            expected_tokens = 6 * len(rows)
            require(native[mode]["signature"][0] == f"tokens={expected_tokens}", mode + " token count")
            totals = []
            for version in ("before", "after"):
                record = native[mode][version]
                if mode != "invalid":
                    data = gzip.decompress((DATA / f"{mode}-{version}.json.gz").read_bytes())
                    for entry in bidi.diagnostics(json.loads(data)):
                        line = entry["locations"][0]["caret"]["line"]
                        require(entry.get("escape-source"), mode + " escaped source")
                        if mode == "any":
                            code = "U+202C" if rows[line-1].text.endswith(bidi.PDF) else "U+2069"
                            require(code in entry["message"] and "unopened context" in entry["message"],
                                    "wrong closing character")
                        else:
                            require("unpaired UTF-8" in entry["message"], "wrong warning category")
                    require(gcc[version][mode] == record and bidi.warning_ranges(data) == record["warnings"],
                            "inconsistent native and GCC diagnostics")
                require(bidi.validate(mode, version, lines, rows, record["warnings"]) == record,
                        mode + " warning locations")
                totals.append(len(record["warnings"]))
            print(mode, len(rows), "cases, warnings", *totals)


def replay(data):
    require(data["source"] == LEX and data["patch"] == digest(PATCH)
            and data["bidi_patch"] == digest(BIDI), "libcpp input")
    require(data["input"] == {"bytes": 6825323,
            "sha256": "9908cec5b1f7b38303e0632465dcd6a2ac2df524963428d6f172b497d167afb4"}, "Qt input")
    require(data["scanner_cases"] == 62400 and len(data["smoke"]) == 3, "local scanner and smoke")
    require([item["preprocessed"] for item in data["replays"]] == [False, True], "lexer modes")
    for row in data["replays"]:
        counts = row["counts"]
        samples = row["samples"]
        require(row["signature"]["tokens"] == 1342001 and counts["lines"] == 157645, "replay size")
        require(counts["slow"] == 0 and counts["max_notes"] == 1, "unexpected line notes")
        require(counts["searches"] == (0 if row["preprocessed"] else 159194), "scanner activation")
        require((counts["hits"], counts["ranges"]) == (1093763, 1357877), "range counts")
        require(len(samples) == 24, "replay round count")
        for i, s in enumerate(samples):
            require(s["order"] == (["lines", "tokens"] if i % 2 else ["tokens", "lines"]), "order")
            require(s["lines_cpu_ns"] > 0 and s["tokens_cpu_ns"] > 0, "CPU time")
        ratio = statistics.median(s["lines_cpu_ns"]/s["tokens_cpu_ns"] for s in samples)
        require(ratio == row["median_paired_ratio"], "replay ratio")
        print("Standalone replay", "stage3" if row["preprocessed"] else "normal", "%.3f%%" % (ratio*100))


if __name__ == "__main__":
    base, candidate, fixed = builds()
    local = read(DATA / "replay.json")
    timing(base, candidate)
    check_bidi(base, fixed, local["bidi"])
    replay(local)
