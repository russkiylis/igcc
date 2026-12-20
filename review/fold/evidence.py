#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the two uninstrumented variants against independent compiler and output records."""
import probe
from stats import HERE, check_variant, load, require
from check_filter import check_screen


def check():
    data = load(HERE / "probe.json")
    totals = probe.verify(data)
    print("skipped probes", sum(totals[c]["probes"] for c in probe.BYPASS),
          "skipped writes", totals["decl_constant"]["identities"])
    same = load(HERE / "data/again-syntax.json")
    for name in ("fold4", "foldstore"):
        build = load(HERE / (name + "-build.json"))
        check_variant(data["control"], build, name)
        project, qt = [load(HERE / "data" / (name + suffix)) for suffix in ("-syntax.json", "-screen.json")]
        score, objects = check_screen(data["control"], data["foldprobe"], name, build, project, same, qt)
        print(name, score["metrics"], "A/A", score["calibration"]["wall"], objects)
        require(not score["advance"], "revisit speed decision")


if __name__ == "__main__":
    check()
