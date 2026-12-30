#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the archived report offline or check a reproduction and its local inputs."""
from argparse import ArgumentParser
from copy import deepcopy
import json
from pathlib import Path
import re
import sys
import unittest

import probe as p
from store import digest, need

RECORDED = p.HERE / "report.json"
PIN = "cf6c39df990ebf5364c3cecb57e5c5d3050f682c938f0a9c0a0a23ee09df3b65"
REPORT = RECORDED
SOURCES = None
CENTRAL = {"QtCore/qalgorithms.h": 32, "QtCore/qarraydata.h": 1, p.MATH: 5}
IMAGE = {**CENTRAL, "QtCore/qcoreapplication_platform.h": 1, "QtGui/qrgba64.h": 8}
EXPECTED = {
    "math": {"consumer17": ("skipped", False), "consumer20": ("miss", True),
             "creator17": ("skipped", False), "creator20": ("miss", False)},
    "queue": {"enabled": ("miss", True), "disabled": ("miss", False)},
    "reporter": {"enabled": ("miss", True), "disabled": ("skipped", False)},
}


def validate(data):
    need((data["format"], data["qt"], data["target"]) == (1, "6.8.2", "x86_64-linux-gnu"), "format")
    need(data["scripts"] == p.scripts(), "script identities")
    need(set(data["images"]) == {"base", "trace"} and len(set(data["images"].values())) == 2,
         "identical controls")
    need(set(data["units"]) == {Path(name).name for name in p.trial.FILES}, "unit list")
    for label, counts in (("qt", (429, 129)), ("creator", (53, 0))):
        inventory = data["inputs"][label]
        need((inventory["count"], inventory["feature_defines"]) == counts, "input scope")
        total = candidates = positions = 0
        for name, unit in data["units"].items():
            row = unit["groups"][label]
            wanted = {} if label == "creator" else IMAGE if name == "imagecontainer.cpp" else CENTRAL
            need(row["eligible"] == wanted, "eligible headers")
            need(all(type(n) is int and n > 0 for n in row["rejected"].values()), "rejections")
            need(row["headers"] == sum(row["rejected"].values()) + len(wanted), "denominator")
            total += row["headers"]
            candidates += len(wanted)
            positions += sum(wanted.values())
        need((total, candidates, positions) == ((471, 14, 161) if label == "qt" else (8, 0, 0)),
             "coverage totals")
    need(set(data["edits"]) == set(EXPECTED), "edit list")
    for label, edit in data["edits"].items():
        need(tuple(edit[k] for k in ("header", "line", "old", "new")) == p.EDITS[label], "edit")
        need(edit["before"] != edit["after"] and edit["offset"] > 0, "header identity")
        need(set(edit["cases"]) == set(EXPECTED[label]), "consumer list")
        for case, obs in edit["cases"].items():
            source = (data["units"]["changestatecommand.cpp"]["source"] if case.startswith("creator")
                      else digest(p.PROGRAMS[label]))
            flags = p.C17 if case.endswith("17") else p.SERIAL if case == "disabled" else p.C20
            need(obs["consumer"] == source and obs["flags"] == list(flags), "changed consumer")
            decision, changed = EXPECTED[label][case]
            need(obs["decision"] == decision and obs["assembly_changed"] is changed and
                 obs["dependencies_changed"] is False, "unexpected result")
            need(obs["selected"] is (decision == "skipped") and 0 <= obs["stored"] <= obs["discarded"],
                 "invalid selection")
            if decision == "skipped":
                need(not changed and obs["visits"] == 1 and obs["stored"] > 0, "invalid hit")
            if label == "queue" or (label == "reporter" and case == "enabled"):
                need(obs["visits"] == 2 and not obs["stored"], "repeated include eligible")


def local(data, sysroot, qmlcomm):
    qt = sysroot / "usr/include" / p.trial.TRIPLE / "qt6"
    need(data["inputs"] == dict(qt=p.inventory(qt, "*/*.h"), creator=p.inventory(qmlcomm, "*/*.h")),
         "different header inventory")
    for name in p.trial.FILES:
        need(data["units"][Path(name).name]["source"] == digest((qmlcomm / name).read_bytes()), "source")
    for edit in data["edits"].values():
        before = (qt / edit["header"]).read_bytes()
        after, slot = p.replacement(before, edit["line"], edit["old"], edit["new"])
        need((digest(before), digest(after), slot[0]) ==
             (edit["before"], edit["after"], edit["offset"]), "different header edit")


class Coverage(unittest.TestCase):
    def test_report(self):
        raw = RECORDED.read_bytes()
        self.assertEqual(digest(raw), PIN)
        self.assertNotRegex(raw, rb"/(?:Users|private|home|tmp|Volumes|work)/")
        expected = json.loads(raw)
        validate(expected)
        current = json.loads(REPORT.read_bytes())
        validate(current)
        # Rebuilt programs may have different image digests. Preserve their identities.
        self.assertEqual({**expected, "images": current["images"]}, current)
        if SOURCES:
            local(current, *SOURCES)

    def test_rejections(self):
        record = json.loads(RECORDED.read_bytes())
        for key, value in (("decision", "miss"), ("selected", False), ("dependencies_changed", True),
                           ("assembly_changed", True), ("visits", 2), ("stored", 0)):
            data = deepcopy(record)
            data["edits"]["reporter"]["cases"]["disabled"][key] = value
            with self.assertRaises(ValueError, msg=key):
                validate(data)
        record["units"]["changestatecommand.cpp"]["groups"]["qt"]["headers"] += 1
        with self.assertRaises(ValueError):
            validate(record)

    def test_limit(self):
        for source, new in ((b"#define FEATURE 1\n", 2), (b"int n = 1;\n", 10),
                            (b"int n = 1;\n", 0), (b"int pair[] = {1, 1};\n", 2)):
            with self.assertRaises(ValueError):
                p.replacement(source, 1, 1, new)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--report", type=Path, default=RECORDED)
    cli.add_argument("--sources", nargs=2, type=Path, metavar=("SYSROOT", "QMLCOMM"))
    args, rest = cli.parse_known_args()
    REPORT, SOURCES = args.report, args.sources
    unittest.main(argv=[__file__, *rest])
