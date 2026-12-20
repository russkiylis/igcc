#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the location index experiments, including the control-only noise run."""
import re

from probe import HERE, check_build, load, quick, require, verify
import diagnostics
from check_filter import check_screen


def check_diagnostics(doc, control, name, build):
    require(doc["builds"] == {"control": control, name: build}
            and doc["test"] == quick.digest(HERE / "diagnostics.py"), "wrong diagnostics run")
    require(doc["rows"].keys() == {f"{mode}-{kind}" for mode in range(3) for kind in ("plain", "pch")},
            "missing mode")
    for rows in doc["rows"].values():
        require(rows.keys() == diagnostics.CASES.keys(), "missing case")
        for case, row in rows.items():
            ok = case in ("ok", "warning")
            fields = {"case.d", "stderr"} | ({"case.o"} if ok else set())
            require(row.keys() == fields | {"status"} and row["status"] == int(not ok)
                    and all(re.fullmatch("[0-9a-f]{64}", row[k]) for k in fields), "wrong outcome")


def check(name):
    data = load(HERE / "probe.json")
    verify(data)
    build = load(HERE / (name + "-build.json"))
    check_build(data["control"], build, name)
    check_diagnostics(load(HERE / (name + "-diagnostics.json")), data["control"], name, build)
    same = load(HERE.parent / "fold/data/again-syntax.json")
    series, qt = [load(HERE / (name + suffix)) for suffix in ("-syntax.json", "-screen.json")]
    score, objects = check_screen(data["control"], data["locprobe"], name, build, series, same, qt)
    require(score["advance"], "revisit screen decision")
    return score, objects


if __name__ == "__main__":
    for variant in ("locindex", "locorder"):
        result, objects = check(variant)
        print(variant, result["metrics"], objects)
