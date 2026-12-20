#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Follow up the fused preprocessing result on actual C++ compilations."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "members"))
from check_filter import load, require, quick, check_paired


def verify():
    control = load(HERE.parent / "members/result.json")["builds"]["control"]
    folder = HERE / "data/ryzen"
    build, project, qt = [load(folder / ("fused-" + tag + ".json")) for tag in ("build", "syntax", "screen")]
    require(build["variant"] == "fused" and build["patch"] == quick.digest(HERE / "fused.patch")
            and build["cc1plus"] != control["cc1plus"] and build["manifest"] == control["manifest"]
            and build["jobs"] == control["jobs"], "different experiment")
    require(all(build["base"][k] == v for k, v in control["base"].items())
            and build["base"]["src/libcpp/macro.cc"] ==
            "db3ae481611cc8ee44d88aa190e00f1ff5b2287230982a4cb8dcfb98fd970f80", "source or build")
    same = load(HERE.parent / "fold/data/again-syntax.json")
    return check_paired(control, "fused", build, project, same, qt)


if __name__ == "__main__":
    score, real = verify()
    print(score["metrics"], real["median_seconds"], real["speedup"])
