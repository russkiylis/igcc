#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure switching between depend and preprocessor lookup within one Qt build."""
from argparse import ArgumentParser
import json
import lzma
from pathlib import Path
from statistics import median
import tempfile

import qt
from experiment import digest, require, compile_count, schedule


STEPS = ("cold", "body", "conditional", "again", "all")
PLANS = {name: dict(zip(STEPS, values, strict=True)) for name, values in (
    ("gcc", ["0"] * 5),
    ("depend", ["auto"] * 5),
    ("cpp", ["cpp"] * 5),
    ("late", ["auto", "auto", "cpp", "cpp", "cpp"]),
    ("seed", ["cpp", "auto", "cpp", "cpp", "cpp"]),
)}


def check(data):
    require(data["schema"] == "igcc-qt-switch-1" and data["modes"] == PLANS, "wrong policies")
    require(not data["pch"] and not data["unity"] and data["config"] == "Debug", "wrong build")
    require(data["rounds"] >= 2 and data["rounds"] % 2 == 0 and data["warmup"] == 1, "rounds")
    case = qt.Case(Path("."), data["units"], data["selected"])
    plan = data["commands"]["plan"]
    require(compile_count("\n".join(plan)) == case.n + 2, "missing compile commands")
    require(data["commands"]["ninja"] == [*qt.NINJA, "-j", str(data["jobs"]), "edit"], "jobs")
    for group, order in zip(data["trials"], schedule(PLANS, data["rounds"]), strict=True):
        require(list(group) == order, "compiler order")
        for mode, rows in group.items():
            qt.check_trial(mode, rows, case, plan=PLANS[mode])
            require(len({r["output"] for r in rows.values()}) == len(STEPS), "ineffective change")
            for key, result in rows.items():
                ref = group["gcc"][key]
                for field in ("objects", "dependencies", "output"):
                    require(result[field] == ref[field], f"{mode}/{key}: different {field}")
                if mode == "late" and key == "conditional":
                    require(result["counters"]["preprocessed_cache_hit"] == 0, "unexpected early lookup")


def summarize(data):
    check(data)
    for mode in PLANS:
        values = [t[mode] for t in data["trials"][1:]]
        times = [median(r[s]["ms"] for r in values) for s in STEPS]
        total = median(sum(t["ms"] for t in r.values()) for r in values)
        hits = [sum(r[s]["counters"]["preprocessed_cache_hit"] for r in values)
                for s in ("conditional", "again")]
        print(mode, *(f"{x/1000:.3f}" for x in times), "total", f"{total/1000:.3f}", "hits", *hits)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("--plot", type=Path, help="run with a QCustomPlot source directory, otherwise verify")
    p.add_argument("--jobs", type=int, default=6)
    p.add_argument("--rounds", type=int, default=4)
    p.add_argument("--units", type=int, default=17)
    p.add_argument("--selected", type=int, default=1)
    args = p.parse_args()
    if args.plot:
        if (args.path.exists() or args.jobs < 1 or args.rounds < 2 or args.rounds % 2
                or not 1 <= args.selected < args.units - 1):
            p.error("use a fresh output, even rounds, positive jobs and a proper subset of channels")
        args.config = "Debug"
        with tempfile.TemporaryDirectory() as d:
            data = qt.run(Path(d).resolve(), args, plans=PLANS)
        data["experiment"] = digest(Path(__file__).read_bytes())
        check(data)
        with lzma.open(args.path, "xt") as f:
            json.dump(data, f, separators=(",", ":"))
    with lzma.open(args.path, "rt") as f:
        saved = json.load(f)
    summarize(saved)


if __name__ == "__main__":
    main()
