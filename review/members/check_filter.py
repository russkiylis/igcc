#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay the saved negative lookup experiment. No compiler or network required."""
from hashlib import sha256
import sys

import shadow
from shadow import HERE, load, quick, require

sys.path.insert(0, str(HERE.parent / "scopes"))
import screen
import verify
sys.path.insert(0, str(HERE.parent / "walk"))
from screen_vis import expected_warnings


def check_qt(stats, build, series):
    totals = shadow.verify(stats)
    control = stats["control"]
    shadow.check_build(control, build, "filter")
    require(build["base"] == stats["shadow"]["base"] and build["cc1plus"] != stats["shadow"]["cc1plus"],
            "timed and shadow builds")
    return totals, check_frontends(control, build, series)


def check_frontends(control, build, series):
    for side, data in (("base", control), ("candidate", build)):
        entry = series["drivers"][side]
        require(entry["name"] == data["variant"] and entry["cc1plus_sha256"] == data["cc1plus"],
                "different frontend")
    manifest, previous = load(quick.LIST), load(quick.BASE / "quick.json")
    quick.check_reference(manifest, previous)
    for key in ("rounds", "archive_sha256", "dependencies", "rebased_headers", "cases_sha256"):
        require(series[key] == previous[key], "Qt input " + key)
    result = quick.summarize(manifest, series)
    require(result["matches"] == result["diagnostics"] == result["original_matches"] == 8,
            "different output")
    return result


WARNING_DIGESTS = {
    "study050a": "16ce0d15212bdfd896ccee6cbc09670b96ed5d3a2210787a6a84f1132be92fbb",
    "study050b": "dac141c43d5b5cfc1b8474059e92035ff6ba89d572585dde26ff9821f82ec846",
}


def check_projects(series, same, candidate, cpus, *, variant="filter", folder="study050a"):
    base = load(HERE.parent / "walk/data/ryzen040-counts.json")
    for run, label, digest in ((series, variant, candidate), (same, "again", base["original"])):
        require(run["machine"] == "x86_64" and run["cpus"] == cpus and run["rounds"] == 8
                and run["labels"] == ["control", label] and len(run["trials"]) == 4, "wrong series")
        require(run["driver_sha256"] == base["driver"] and
                run["frontends"] == {"control": base["original"], label: digest}, "different compiler")
    inputs = {row["name"]: row for row in verify.read("syntax")["trials"]}
    for row in inputs.values():
        row["flags"] = [v.replace("aarch64-linux-gnu", "x86_64-linux-gnu") for v in row["flags"]]
    # Derive the expected diagnostics from the archived warnings, never from the run under test.
    key = ("qcustomplot", "syntax")
    warnings = expected_warnings()[key].replace(b"/work/vis042", b"/work/" + folder.encode("ascii"))
    require(sha256(warnings).hexdigest() == WARNING_DIGESTS[folder], "warnings")
    return screen.screen(series, {(name, "syntax") for name in verify.PROJECTS}, reference=same,
                         inputs=inputs, expected_stderr={key: warnings})


def check_screen(control, instrument, variant, build, project, same, qt):
    require(build["base"] == instrument["base"] and build["cc1plus"] != instrument["cc1plus"],
            "timed build is not independent")
    return check_paired(control, variant, build, project, same, qt)


def check_paired(control, variant, build, project, same, qt):
    result = check_projects(project, same, build["cc1plus"], 12, variant=variant, folder="study050b")
    for side, name in (("base", "control"), ("candidate", variant)):
        script = f'#!/bin/bash\nexport COMPILER_PATH=/work/study050b/out/{name}\nexec /usr/bin/g++ "$@"\n'
        require(qt["drivers"][side]["driver_sha256"] == sha256(script.encode()).hexdigest(),
                "unexpected Qt wrapper")
    return result, check_frontends(control, build, qt)


if __name__ == "__main__":
    build = load(HERE / "filter-build.json")
    print(check_qt(load(HERE / "shadow.json"), build, load(HERE / "filter-screen.json")))
    for host, cpus in (("ryzen", 12), ("intel", 4)):
        series, same = [load(HERE / f"data/{host}-{v}.json") for v in ("filter", "again")]
        verdict = check_projects(series, same, build["cc1plus"], cpus)
        print(host, verdict)
        require(not verdict["advance"], "update experimental decision")
