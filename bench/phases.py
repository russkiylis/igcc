#!/usr/bin/env python3
"""GCC's own phase time and GGC allocation counters. Separate from wall benchmarks."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from common import ENV
from components import workloads

p = argparse.ArgumentParser()
p.add_argument("output")
p.add_argument("--igcc", action="store_true")
args = p.parse_args()
results = {}
with tempfile.TemporaryDirectory() as d:
    for name, command in workloads():
        cc, *flags = command
        if args.igcc:
            cc = "i" + cc
        p = subprocess.run([cc, *flags, "-ftime-report", "-o", Path(d) / "unit.o"],
                           env=ENV | {"IGCC_CACHE": "0"}, capture_output=True,
                           check=True, text=True)
        phases = [line.strip() for line in p.stderr.splitlines()
                  if line.strip().startswith(("phase ", "TOTAL", "Time variable"))]
        if len(phases) < 3:
            raise RuntimeError(p.stderr[:500])
        results[name] = {"args": [str(x) for x in p.args[:-2]], "report": phases}
        print(name, *phases, sep="\n")
Path(args.output).write_text(json.dumps(results, indent=2) + "\n")
