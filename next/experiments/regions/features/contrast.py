#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Probe all 4 x 4 edits selected by contrasting the four Qt read sets."""
from contextlib import chdir
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

import gate
from measure import DEF, HERE, digest, invoke, need, pair, trial
from strict import outcome


def run(ref, traced, root, creator):
    tool = trial.Tool(ref, traced, root, None, True)
    need(tool.identities["base"] != tool.identities["trace"], "independent compiler")
    real = root / "usr/include" / trial.TRIPLE / "qt6"
    units = {}
    with TemporaryDirectory(dir=HERE) as tmp, chdir(tmp):
        qt = Path.cwd() / "qt6"
        shutil.copytree(real, qt, symlinks=True)
        header = qt / "QtCore/qtcore-config.h"
        need(header.resolve() == header and header.stat().st_nlink == 1, "copy only")
        original = header.read_bytes()
        tool.flags = [s.replace(str(real), str(qt)).replace("../src/", str(creator)+"/")
                      for s in tool.flags]
        need(gate.options(tool.flags), "command family")
        for filename in trial.FILES:
            src = creator / filename
            base = pair(tool, src)
            need(not base[0] and not base[1] and base[2], "baseline")
            rc, err, out, dep = invoke(tool, ref, src, "-dD")
            need(not rc and not err and dep == base[3], "preprocessing baseline")
            names = DEF.findall(out)
            edits = {}
            units[src.name] = dict(source=digest(src.read_bytes()), edits=edits)
            for key in gate.KEYS:
                entry = gate.record(tool, src, header, key, base)
                header.write_bytes(gate.switch(original, key))
                decision, cur = gate.checked(tool, src, header, key, entry)
                header.write_bytes(original)
                short = key.decode().removeprefix("QT_FEATURE_")
                edits[short] = dict(definitions=names.count(key), **outcome(decision, base, cur))
                print(src.name, short, decision, edits[short]["equivalent"], flush=True)
    return dict(format=1, images=tool.identities, header=digest(original), units=units,
                scripts={n: digest((HERE/n).read_bytes())
                         for n in ("contrast.py", "strict.py", "measure.py", "gate.py")})


if __name__ == "__main__":
    *paths, out = map(Path, sys.argv[1:])
    need(not out.exists(), "new report")
    report = run(*(p.resolve(strict=True) for p in paths))
    with out.open("x") as f:
        json.dump(report, f, sort_keys=True, indent=2)
        f.write("\n")
