#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Use GCC's timevars on the exact Qt 6 inputs. Never mix profiling and speed runs."""
from argparse import ArgumentParser
from collections import Counter
import json
import os
from pathlib import Path
import platform
import re
from subprocess import run
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"bench/github"))
import quick

require = quick.require


def counters(stderr):
    values = {}
    for line in stderr.splitlines():
        if ":" not in line:
            continue
        name, r = line.split(":", 1)
        name = name.strip()
        if not re.fullmatch(r"[A-Za-z0-9 _+.,&'()/-]{1,62}", name):
            continue
        columns = re.sub(r"\(\s*\d+%\)", "", r).split()
        if len(columns) < 2 or not re.fullmatch(r"\d+\.\d+", columns[0]):
            continue
        # GCC 16 reports wall time and GGC memory on Debian.
        if len(columns) >= 4 and all(re.fullmatch(r"\d+\.\d+", c) for c in columns[:3]):
            values[name] = round(float(columns[2])*1000)
        else:
            values[name] = round(float(columns[0])*1000)
    require("TOTAL" in values and (values["TOTAL"] < 100 or
            {"phase parsing", "preprocessing"}.issubset(values)), stderr[-550:])
    return values


def measure(a, root):
    env = quick.environment() | {"IGCC_PIPE": "0"}
    data = json.loads(quick.LIST.read_text())
    db = quick.BASE/"plans/real-gcc/compile_commands.json"
    tool = a.compiler.absolute()
    require(a.rounds in range(1, 11) and os.geteuid() != 0 and
            quick.digest(a.archive) == "8f462c9d575128205428b5ef922c816bf20774ea8a8b03ba176ab93ea3e33ee0",
            "use a regular account and the pinned archive")
    quick.unpack(a.archive, root)

    def get(flag):
        return run([tool, flag], check=True, env=env, capture_output=True, text=True).stdout.strip()

    result = dict(arch=platform.machine(), version=get("-dumpfullversion"), compiler=quick.digest(tool),
                  program=quick.digest(Path(get("-print-prog-name=cc1plus"))),
                  inputs=quick.digest(quick.LIST), archive=quick.digest(a.archive), pch=False, cache=False,
                  rounds=a.rounds, units={})
    included = Counter()
    sizes = {}
    require(result["version"] == "16.2.0", "GNU 16.2 required")
    for case, opts, source in quick.compiler_rows(data, db):
        name = case["id"]
        unit = result["units"][name] = dict(samples=[])
        obj = root/"unit.o"
        headers = set()
        command = [tool, *quick.rebase_flags(opts, root), "-ftime-report", "-c",
                   source.replace(quick.ORIGINAL, str(root)), "-o", obj]
        for turn in range(a.rounds):
            proc = run(command, env=env, capture_output=True, cwd=root/"real-gcc", timeout=300)
            require(proc.returncode == 0, str(proc.stderr[-650:]))
            times = counters(proc.stderr.decode(errors="replace"))
            unit["samples"].append(times)
            require(unit.setdefault("object", quick.digest(obj)) == quick.digest(obj), "unstable object")
            obj.unlink()
            print(name, turn, "ms total", times["TOTAL"], "preprocessing", times.get("preprocessing"),
                  "parsing", times.get("phase parsing"), flush=True)
        # Take the dependency set separately. -H changes I/O and includes guard diagnostics.
        lines = run([*command, "-H"], env=env, capture_output=True, check=True, cwd=root/"real-gcc",
                    timeout=300).stderr.decode(errors="replace")
        require(quick.digest(obj) == unit["object"], "-H changed object")
        obj.unlink()
        for entry in re.findall(r"^\.+ (.+)$", lines, re.M):
            f = (root/"real-gcc"/entry).resolve()
            if f.is_file():
                headers.add(f)
                sizes[f] = f.stat().st_size
        require(headers or all(sample["TOTAL"] < 100 for sample in unit["samples"]), name)
        unit["includes"] = len(headers)
        included.update(headers)
    result["headers"] = {str(n): dict(files=sum(cnt == n for cnt in included.values()),
                                     bytes=sum(sizes[p] for p, cnt in included.items() if cnt == n))
                         for n in sorted(set(included.values()))}
    return result


def verify(report, source=None):
    require(report["inputs"] == quick.digest(quick.LIST) and report["version"] == "16.2.0"
            and not report["pch"] and not report["cache"], "inputs")
    names = [x["id"] for x in json.loads(quick.LIST.read_text())["cases"]]
    require(list(report["units"]) == names and 0 < report["rounds"] <= 10, "inputs")
    if source:
        data = json.loads(source.read_text())
        cfg = data["drivers"]
        sides = [k for k in cfg if cfg[k]["cc1plus_sha256"] == report["program"]
                 and cfg[k]["driver_sha256"] == report["compiler"]]
        require(len(sides) == 1 and report["archive"] == data["archive_sha256"], "driver mismatch")
        for run_ in data["runs"]:
            if run_["side"] == sides[0]:
                for sample in run_["samples"]:
                    require(sample["object_sha256"] == report["units"][sample["id"]]["object"], "object mismatch")
    total = Counter()
    for unit in report["units"].values():
        require(len(unit["samples"]) == report["rounds"] and unit["includes"] >= 0, "missing rounds")
        for sample in unit["samples"]:
            require(0 <= sample.get("preprocessing", 0) <= sample.get("phase parsing", 0)+20
                    and sample.get("phase parsing", 0) <= sample["TOTAL"]+20 and
                    (sample["TOTAL"] < 100 or {"phase parsing", "preprocessing"} <= sample.keys()), "timevars")
            total.update(sample)
    files = report["headers"]
    custom = sum(u["includes"] for u in report["units"].values())
    require(sum(int(k)*v["files"] for k, v in files.items()) == custom, "include count")
    print("headers", sum(v["files"] for v in files.values()), "distinct,", custom, "per-unit sum")
    print("timevars, wall ms and % of instrumented total (nested, do not add)")
    for k in ("TOTAL", "phase parsing", "phase lang. deferred", "phase opt and generate",
              "preprocessing", "template instantiation", "name lookup", "overload resolution"):
        if k in total:
            print(k, total[k], round(100*total[k]/total["TOTAL"], 2))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--archive", type=Path)
    p.add_argument("--compiler", type=Path, default=Path("/usr/bin/ig++"))
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--report", type=Path, help="additionally check identities against a timing report")
    a = p.parse_args()
    if a.archive:
        require(not a.output.exists(), "choose a new output")
        with TemporaryDirectory(prefix="qt-sample-") as path:
            doc = measure(a, Path(path))
        verify(doc, a.report)
        with a.output.open("x") as f:
            f.write(json.dumps(doc, indent=2)+"\n")
    else:
        verify(json.loads(a.output.read_text()), a.report)
