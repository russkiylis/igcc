#!/usr/bin/env python3
"""Probe the GCC garbage collector on a template-heavy working set."""
import argparse
from functools import partial
import hashlib
from pathlib import Path
import statistics
import tempfile

from common import ROOT, measure, save, timed

p = argparse.ArgumentParser()
p.add_argument("output")
p.add_argument("--candidate", type=Path)
p.add_argument("--rounds", type=int, default=5)
p.add_argument("--installed", action="store_true")
args = p.parse_args()
trials = []
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    for mode, flags in {"debug": ["-O0", "-g"], "release": ["-O2"]}.items():
        variants = {"GCC": ("g++", [], {})}
        if args.installed:
            variants.update({"igcc": ("ig++", [], {"IGCC_CACHE": "0"})})
        elif args.candidate:
            for size in (0, 262144, 393216):
                params = [f"--param=ggc-min-heapsize={size}"] if size else []
                variants["BOLT-" + str(size or "default")] = (
                    "g++", ["-pipe", *params], {"COMPILER_PATH": str(args.candidate)})
        rss = {k: [] for k in variants}
        digests = {k: set() for k in variants}
        def one(label):
            cc, opts, env = variants[label]
            elapsed = timed("/usr/bin/time", "-o", d/"rss", "-f", "%M", cc, "-std=c++20",
                            "-I/usr/include/eigen3", *flags, *opts, "-frandom-seed=igcc",
                            "-c", ROOT/"eigen.cpp", "-o", d/"eigen.o", cwd=d, env=env)
            rss[label].append(int((d/"rss").read_text()))
            digests[label].add(hashlib.sha256((d/"eigen.o").read_bytes()).hexdigest())
            return elapsed
        row = measure("Eigen "+mode, {k: partial(one, k) for k in variants}, args.rounds)
        row["median_peak_kib"] = {k: statistics.median(v[1:]) for k, v in rss.items()}
        row["sha256"] = {k: sorted(v) for k, v in digests.items()}
        print(row["median_peak_kib"], flush=True)
        trials.append(row)
        save(args.output, trials)
        if args.installed and len(set.union(*digests.values())) != 1:
            raise RuntimeError(f"{mode}: differing object bytes, see result file")
