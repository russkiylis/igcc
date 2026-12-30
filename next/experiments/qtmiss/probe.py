#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run only the staged lab6 planner. Emit row numbers and equality classes."""
import json
from pathlib import Path
import re
import runpy
import sys

HERE = Path(__file__).resolve().parent
ANGLES = HERE.parents[1] / "angles"
QT = re.compile(rb"<Qt[A-Za-z0-9]+/(?:[A-Za-z0-9_]+/)*[A-Za-z0-9_]+\.h>")


def direct(data, pattern, normalize):
    match = pattern.match(data)
    if (match and match.end() < min(len(data), 8192)
            and b".." not in match[2] and b"//" not in match[2]):
        return match[0], (normalize(match[1]), match[2])
    return None


def collect(root):
    # A fresh isolated interpreter avoids accidentally importing lab4 modules.
    tool = root / "bin/igcc-lab-plan"
    build = root / "real-gcc"
    api = runpy.run_path(str(tool))
    import gate
    import notices
    sys.path.append(str(ANGLES))
    import sample_plan

    plans = json.loads((ANGLES / "results/qt-plans.json").read_bytes())["plans"]
    for minimum in (2, 3):
        data = sample_plan.observe(tool, build, minimum, True, True)
        gate.need(data == plans[f"both-{minimum}"], "different lab6 selection")
    labels = plans["both-3"]["labels"]
    rows = json.loads((build / "compile_commands.json").read_bytes())
    pattern = re.compile(rb"(" + gate.plan.BANNER + rb")#include (<" + gate.PATH + rb">)\n")
    guarded, angles = [], []
    shapes, guards, exact, notices_keys = {}, {}, {}, {}

    def number(table, key):
        return table.setdefault(key, len(table))

    for i, (row, label) in enumerate(zip(rows, labels, strict=True)):
        if label not in "GSX":
            continue
        path = Path(row["file"])
        first = direct(path.read_bytes(), pattern, notices.normalized)
        if first:
            gate.need(label in "SX", "direct include already shared")
            angles.append([i, number(exact, first[0]), number(notices_keys, first[1])])
            continue
        try:
            _, inner, shared, _ = gate.inspect(path)
        except (OSError, ValueError):
            gate.need(label != "G", "missed selected guard")
            continue
        if QT.fullmatch(shared[-1]):
            macro = gate.FIRST.match(inner)[2]
            guarded.append([i, number(shapes, shared), number(guards, macro)])
    return dict(guarded=guarded, direct=angles)


if __name__ == "__main__":
    print(json.dumps(collect(Path(sys.argv[1])), separators=(",", ":")))
