#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replicate the 4 x 4 contrast with one feature trace per revision and no -E."""
from contextlib import chdir
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from check import HERE, checked, digest, events, gate, need, pair, record, save
from measure import trial


def summary(stream, previous):
    short = lambda k: k.decode().removeprefix("QT_FEATURE_")
    visible = {short(k): events(stream, k) for k in stream if 'd' in events(stream, k)}
    sets = {"visible": set(visible),
            "observed": {k for k, seq in visible.items() if "u" in seq},
            "repeated": {k for k, seq in visible.items() if seq.count("d") != 1}}
    counts = {}
    for name, names in sets.items():
        counts[name] = len(names)
        counts[name+"_difference"] = len(names.symmetric_difference(previous[name]))
    counts["no_other_event"] = sum(seq == "d" for seq in visible.values())
    counts["prior_absence"] = sum("n" in seq for seq in visible.values())
    counts["mutated"] = sum("x" in seq for seq in visible.values())
    return counts


def run(ref, traced, root, creator, out):
    tool = trial.Tool(ref, traced, root, None, True)
    previous = json.loads((HERE.parent / "features/report.json").read_bytes())
    contrast = json.loads((HERE.parent / "features/contrast.json").read_bytes())
    need(tool.identities["base"] != tool.identities["trace"], "independent compiler")
    need(tool.identities["base"] == previous["images"]["base"] == contrast["images"]["base"],
         "expected the previous reference")
    real = root / "usr/include" / trial.TRIPLE / "qt6"
    units = {}
    with TemporaryDirectory(dir=traced.parent) as tmp, chdir(tmp):
        qt = Path.cwd() / "qt6"
        shutil.copytree(real, qt, symlinks=True)
        header = qt / "QtCore/qtcore-config.h"
        need(header.resolve() == header and header.stat().st_nlink == 1, "copy only")
        original = header.read_bytes()
        need(digest(original) == contrast["header"], "same header")
        tool.flags = [s.replace(str(real), str(qt)).replace("../src/", str(creator)+"/")
                      for s in tool.flags]
        need(gate.options(tool.flags), "command family")
        for filename in trial.FILES:
            src = creator / filename
            old = contrast["units"][src.name]
            need(digest(src.read_bytes()) == old["source"], "same input")
            base = pair(tool, src)
            need(not base[0] and not base[1] and base[2], "baseline")
            counts = summary(base[6], previous["units"][src.name])
            print(src.name, counts, flush=True)
            edits = {}
            units[src.name] = dict(source=old["source"], counts=counts, edits=edits)
            for key in gate.KEYS:
                entry = record(tool, src, header, key, base)
                header.write_bytes(gate.switch(original, key))
                row = checked(tool, src, header, key, entry, base)
                header.write_bytes(original)
                short = key.decode().removeprefix("QT_FEATURE_")
                edits[short] = row
                prior = old["edits"][short]
                need(all(v == prior[k] for k, v in row.items() if k not in ("before", "after")),
                     "different decisions or controls")
                print(short, row["before"], row["after"], row["decision"], row["equivalent"], flush=True)
    save(out, tool, "real.py", dict(header=contrast["header"], units=units))


if __name__ == "__main__":
    *paths, out = map(Path, sys.argv[1:])
    need(not out.exists(), "new report")
    run(*(p.resolve(strict=True) for p in paths), out)
