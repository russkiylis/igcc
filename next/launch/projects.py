#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit the actual installed launcher on two CMake projects. Collect no source text or paths."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import shutil
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent/"experiments/qml"))
import app as qml
from inputs import PIN, digest, require
from sdktool import configure, extract, outputs, prefixes, query

CXX = Path("/usr/bin/ig++")
LAUNCH = Path("/usr/bin/igcc-lab-launch")
GROUPS = {"sdktool": 17, "controls": 64}
ORDERS = (("default", "live"), ("live", "default"), ("live", "default"), ("default", "live"))


def command(exe):
    if exe:
        return ["/usr/bin/python3", "-I", "-B", str(exe/"session.py")]
    return ["igcc-lab", "build"]


def run(root, args):
    qml.ENV.update(QT_HASH_SEED="0", LC_ALL="C.UTF-8")
    trial = args.engine
    launcher = trial/"igcc-lab-launch" if trial else LAUNCH
    count = GROUPS[args.project]
    doc = dict(format=1, project=args.project, mode=args.mode, jobs=2, opt=args.level,
               scripts={k: digest((ROOT/k).read_bytes()) for k in ("projects.py", "smoke.py")},
               engine=qml.compiler((trial or Path("/usr/lib/igcc-lab"))/"cxx"),
               reference=qml.compiler(CXX), client=digest(launcher.read_bytes()), runs=[])
    if args.project == "sdktool":
        doc["source"] = prefixes.ARCHIVE_SHA
        src = extract(root, args.input)
    else:
        doc["source"] = PIN
        src, names = qml.fixture(root, args.input, count)

    def one(side):
        folder = root/"build"
        if args.project == "sdktool":
            require(args.level == 0, "sdktool uses -O0")
            _, _, targets = configure(folder, src, CXX, False)
        else:
            _, owners, targets, _ = qml.configure(folder, src, CXX, names, False, "-O"+str(args.level))
        report = root/"result.json"
        if side == "default":
            cmd = ["cmake", "--build", folder, "--parallel", "2"]
        else:
            query(root, "cmake", "-S", src, "-B", folder, "-DCMAKE_CXX_COMPILER_LAUNCHER="+str(launcher))
            cmd = [*command(trial), str(folder), "--report", report, "--verbose", "-j", "2"]
            if side == "checked":
                cmd.append("--check")
        require(all(not (folder/k).exists() for k in targets), "dirty build")
        db = json.loads((folder/"compile_commands.json").read_text())
        opts = digest(json.dumps(db, sort_keys=True).replace(str(root), "<ROOT>").encode())
        require(opts == doc.setdefault("options", opts), "different compiler flags")
        start = monotonic_ns()
        p = subprocess.run(cmd, env=qml.ENV, cwd=root, capture_output=True, timeout=420)
        elapsed = monotonic_ns()-start
        require(not p.returncode, ("build failed", p.returncode, p.stdout[-600:], p.stderr[-480:]))
        if args.project == "sdktool":
            result = outputs(folder, targets)
        else:
            result = qml.inspect(folder, names, owners, targets)
        timing = dict(side=side, ns=elapsed)
        if side != "default":
            timing["report"] = live = json.loads(report.read_text())
            report.unlink()
            step, = live["steps"]
            require(step["served"] >= count and step["reused"] > 0
                    and (not live["check"] or step["verified"] == step["served"]),
                    ("unexpected coverage", step["results"], p.stderr[-450:]))
            print("  candidates", step["candidates"], "served", step["served"],
                  "reused", step["reused"], "direct", step["direct"], flush=True)
        require(result == doc.setdefault("products", result), "changed application product")
        timing["products"] = digest(json.dumps(result, sort_keys=True).encode())
        print(args.project, side, round(elapsed/1e9, 3), len(result["objects"]), result["binary"][:12], flush=True)
        doc["runs"].append(timing)
        shutil.rmtree(folder)

    if args.mode == "checked":
        one("default")
        one("checked")
    else:
        for order in ORDERS if args.mode == "balanced" else ORDERS[:1]:
            for side in order:
                one(side)
        for side in ORDERS[0]:
            print(side, median(r["ns"] for r in doc["runs"] if r["side"] == side)/1e9)
    return doc


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("project", choices=GROUPS)
    cli.add_argument("input", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--mode", choices=("checked", "pair", "balanced"), default="checked")
    cli.add_argument("--level", type=int, choices=(0, 3), default=0)
    cli.add_argument("--engine", type=Path)
    args = cli.parse_args()
    args.input = args.input.resolve()
    if args.engine:
        args.engine = args.engine.resolve()
    require(not args.output.exists(), "existing report")
    with TemporaryDirectory() as scratch:
        report = run(Path(scratch).resolve(), args)
    with args.output.open("xb") as f:
        f.write(gzip.compress((json.dumps(report, sort_keys=True, indent=2)+"\n").encode(), mtime=0))
