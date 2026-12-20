#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Publish CTest outcomes for the timed Qt builds without machine paths or Qt logs."""
from argparse import ArgumentParser
import json
import math
from pathlib import Path
import re
import sys
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from qt_build import BENCH, compare, require, save, sha

SCRIPT = BENCH/"test_qt.sh"


def selected():
    match = re.search(r"^names=\(([a-z0-9\s]+)\)$", SCRIPT.read_text(), re.MULTILINE)
    require(match, "test selection")
    names = sorted("tst_"+name for name in match.group(1).split())
    require(len(set(names)) == len(names) == 24, "duplicate or missing tests")
    return names


def read_suite(xml):
    tree = ElementTree.parse(xml).getroot()
    names = selected()
    require(tree.tag == "testsuite" and int(tree.get("tests")) == len(names)
            and all(int(tree.get(key, "0")) == 0 for key in ("errors", "failures", "disabled", "skipped")),
            "CTest suite incomplete")
    entries = tree.findall("testcase")
    require(sorted(t.get("name") for t in entries) == names, "different tests")
    for item in entries:
        require(item.get("status") == "run" and not any(item.findall(k) for k in ("skipped", "error", "failure"))
                and math.isfinite(float(item.get("time"))) and float(item.get("time")) >= 0, item.get("name"))
    return dict(xml_sha256=sha(xml), passed=names)


def verify(result, reports):
    compare(list(reports.values()))
    require(result["schema"] == 1 and result["script"] == sha(SCRIPT)
            and set(result["runs"]) == set(reports), "stale test set")
    for driver, path in reports.items():
        data = json.loads(path.read_text())
        run = result["runs"][driver]
        require(data["target"] == "all" and data["package"]["driver"] == driver
                and "timing" in data and run["summary"] == sha(path)
                and re.fullmatch("[a-f0-9]{64}", run["xml_sha256"]) and run["passed"] == selected(),
                (driver, "missing tests or different build"))
        print(driver, len(run["passed"]), "CTest programs passed")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--results", type=Path, help="original results directory with JUnit XML to summarize")
    p.add_argument("--clang", action="store_true")
    a = p.parse_args()
    drivers = ("gcc", "igcc", "clang") if a.clang else ("gcc", "igcc")
    root = a.results or a.output.parent
    reports = {name: root/f"real-{name}-summary.json" for name in drivers}
    if a.results:
        result = dict(schema=1, script=sha(SCRIPT), runs={})
        for name, report in reports.items():
            result["runs"][name] = dict(summary=sha(report), **read_suite(root/f"real-{name}-tests/result.xml"))
        verify(result, reports)
        save(a.output, result)
    else:
        verify(json.loads(a.output.read_text()), reports)
