#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check single-source CMake sessions, including the cost of the first real edit."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
from statistics import median
import sys
import tarfile

from timing_focus import HERE, MESSAGES, digest, edits, prefixes, require, totals, variants, verify_change
import edges
sys.path.insert(0, str(HERE.parents[1]/"launch"))
import audit
from audit import compiler, pos, sha

RESULTS = HERE/"results"
TARGET = "CMakeFiles/sdktool.dir/main.cpp.o"
MAIN = "58a34768c6a6e44bc07f9c608480ff9329a508560eab4382a9672dc023044a90"


def inputs(tarball):
    require(digest(tarball.read_bytes()) == prefixes.ARCHIVE_SHA, "Qt Creator archive")
    with tarfile.open(tarball, "r|gz") as tar:
        for e in tar:
            if e.name == prefixes.TREE+"src/tools/sdktool/main.cpp" and e.isfile():
                source = tar.extractfile(e).read()
                require(digest(source) == MAIN, "original main.cpp")
                return [digest(s) for s in variants(source)]
    raise ValueError("missing original source")


def read(key, info):
    data = gzip.decompress((RESULTS/(key+".json.gz")).read_bytes())
    require(not audit.PRIVATE.search(data) and b"private_focus_failure" not in data, "private field")
    doc = json.loads(data)
    require(doc["format"] == 1 and doc["engine"] == compiler(info["cc1plus"])
            and doc["client"] == info["client"], "wrong engine")
    return doc


def session(trial, products, checked, target=TARGET, cut=922):
    report = trial["report"]
    rows = report["steps"]
    require(report["format"] == 1 and report["mode"] == "focus" and report["jobs"] == 2
            and report["check"] is checked and report["version"] == audit.VERSION
            and report["interactive"] and len(rows) == len(products)
            and pos(report["close_ns"]) and trial["close_ns"] >= report["close_ns"], "session")
    for i, (row, app, step) in enumerate(zip(rows, products, trial["steps"])):
        require(row["status"] == row["direct"] == 0 and row["groups"] == row["launched"] ==
                row["served"] == row["candidates"] == 1 and row["verified"] == int(checked)
                and row["reused"] == int(i > 0) and row["results"] == {"shared":1}
                and 0 < row["plan_ns"] <= row["ns"] <= step["ns"], "wrong session counters")
        event, = row["events"]
        require(event["mode"] == "single" and event["slot"] == 0 and event["result"] == "shared"
                and event["object"] == app["objects"][target]["obj"], "wrong object")
        require(event["frontend_ns"]+event["assemble_ns"] == event["trial_ns"]
                and event["trial_ns"]+event.get("setup_ns", 0)+event.get("check_ns", 0)
                <= event["ns"] <= row["ns"] and pos(event["frontend_ns"]) and pos(event["assemble_ns"]),
                "clock")
        require(("setup_ns" in event) == (i == 0) and ("check_ns" in event) is checked
                and (not checked or pos(event["check_ns"])), "check or setup count")
        if i == 0:
            require(event["prefix_bytes"] == cut and pos(event["setup_ns"]) and pos(event["tokens"])
                    and pos(event["rss_kib"]) and pos(event["search"]["hits"]), "missing initial parse")


def verify(doc, expected_edits, checked, profile):
    require(doc["profile"] == profile and sha(doc["initial_sections"]), "debug profile")
    require(doc["source"] == prefixes.ARCHIVE_SHA and doc["original"] == MAIN and doc["jobs"] == 2
            and doc["target"] == TARGET and doc["mode"] == ("checked" if checked else "balanced")
            and doc["edits"] == expected_edits and len(set(expected_edits)) == len(MESSAGES) == 12
            and all(map(sha, expected_edits)) and sha(doc["flags"]), "source and options")
    require(doc["scripts"] == {k:digest((HERE/k).read_bytes()) for k in ("timing_focus.py", "focus.py")}
            and doc["launcher"] == digest(Path(edits.__file__).read_bytes())
            and doc["reference"] == compiler(audit.REF), "experiment version")
    sides = ["checked"] if checked else [key for group in edits.ORDERS for key in group]
    require([s["side"] for s in doc["runs"]] == sides, "run order")
    if not checked:
        require(doc["plain"] == compiler(audit.PLAIN), "GCC baseline")
    prev = doc["initial"]
    apps = doc["products"]
    require(len(apps) == 12 and all(len({app[k] for app in [prev, *apps]}) == 13 for k in ("binary", "help")),
            "missing updated program")
    audit.product(prev, "sdktool")
    for app in apps:
        audit.product(app, "sdktool")
        verify_change(prev, app, TARGET)
        prev = app
    hashes = [edits.fingerprint(app) for app in apps]
    help_hashes = [doc["initial_help"], *(s["help"] for s in doc["runs"][0]["steps"])]
    require(len(set(help_hashes)) == 13 and all(map(sha, help_hashes)), "unchanged normalized help")
    sections = [s["sections"] for s in doc["runs"][0]["steps"]]
    require(all(map(sha, sections)), "section tables")
    for trial in doc["runs"]:
        require([s["sections"] for s in trial["steps"]] == sections, "different debug sections")
        require([s["help"] for s in trial["steps"]] == help_hashes[1:], "different program output")
        require([s["products"] for s in trial["steps"]] == hashes, "different build")
        for row in trial["steps"]:
            counts, times = row["ninja"]["edges"], row["ninja"]["ms"]
            require(counts["link"] == counts["compile"] == 1 and "archive" not in counts
                    and pos(row["ns"]) and all(map(pos, times.values()))
                    and 0 < sum(times.values())*1000000 <= row["ns"]+2000000, "Ninja clock or edges")
        if trial["side"] in ("live", "checked"):
            session(trial, apps, checked)
        else:
            require(trial["close_ns"] == 0 and "report" not in trial, "unexpected controller")


def summary(doc):
    values = {}
    for key in edits.SIDES:
        rows = [s for s in doc["runs"] if s["side"] == key]
        first, rest, all_in = (median(x)/1e9 for x in zip(*(totals(r) for r in rows)))
        values[key] = first, rest, all_in
        print(key, f"first, other {len(doc['edits'])-1}, all with shutdown", *[round(v, 4) for v in values[key]])
    for name in edits.SIDES[:2]:
        print(name, "ratios", *[round(x/y, 3) for x, y in zip(values[name], values["live"])])
    return values


def check(source=None, profile="lean"):
    info = json.loads((audit.RESULTS/"identity.json").read_text())
    audit.identity(info)
    prefix = "" if profile == "lean" else "debug-"
    doc = read(prefix+"timing", info)
    control = read(prefix+"checked", info)
    expected = inputs(source) if source else control["edits"]
    verify(doc, expected, False, profile)
    verify(control, expected, True, profile)
    # Separate runs have different absolute paths, even in the program's help text.
    def normalized(data):
        return [data["initial_help"], *(s["help"] for s in data["runs"][0]["steps"])]

    require(doc["flags"] == control["flags"] and normalized(doc) == normalized(control),
            "command line or normalized help differs")
    if profile == "lean":
        edges.verify(read("edges", info))
        require(doc["flags"] == json.loads(audit.read("edits-sdktool"))["options"], "compiler options")
    print(profile)
    return summary(doc)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--creator", type=Path, help="also rederive all twelve edits from the Qt Creator tarball")
    path = cli.parse_args().creator
    for profile in ("lean", "debug"):
        check(path, profile)
