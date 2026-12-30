#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the research filter. No result is ever served to a build."""
from contextlib import chdir
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import gate
from measure import HERE, pair, digest, need
from witnesses import CASES, SOURCE

HEADER = Path("qtcore-config.h")
KEY = b"QT_FEATURE_sharedmemory"
INPUT = b"#define QT_FEATURE_sharedmemory 1\n#define QT_FEATURE_permissions 1\n"
EXTRA = {
    "unused-g0": CASES["unused"],
    "unused-g2": CASES["unused"],
    "second-edit": CASES["unused"],
    "twice": '#include "qtcore-config.h"\nint result;',
    "undef": "#undef QT_FEATURE_example\nint result;",
    "action": CASES["unused"],
}
DEBUG = {"debug": "-g3", "unused-g0": "-g0", "unused-g2": "-g2"}


def outcome(decision, old, new):
    return dict(decision=decision, equivalent=old[:4] == new[:4], status=new[0],
                diagnostics=bool(new[1]), assembly_equal=old[2] == new[2],
                dependencies_equal=old[3] == new[3])


def run(ref, traced):
    images = {"base": digest(ref.read_bytes()), "trace": digest(traced.read_bytes())}
    need(images["base"] != images["trace"], "independent compiler")
    results = {}
    for case, body in (CASES | EXTRA).items():
        with TemporaryDirectory(dir=HERE) as tmp, chdir(tmp):
            tool = SimpleNamespace(ref=ref, trial=traced, identities=images,
                env=dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000"),
                flags=[*gate.BASIC, DEBUG.get(case, "-g"), "-Werror", "-frandom-seed=features"])
            SOURCE.write_text('#include "qtcore-config.h"\n'+body.replace("example", "sharedmemory")+'\n')
            HEADER.write_bytes(INPUT)
            base = pair(tool, SOURCE)
            need(not base[0] and not base[1], "baseline")
            entry = gate.record(tool, SOURCE, HEADER, KEY, base)
            data = gate.switch(INPUT, KEY)
            if case == "second-edit":
                data = gate.switch(data, b"QT_FEATURE_permissions")
            if case == "optional":
                Path("optional.h").write_text("// now present\n")
            if case == "action":
                tool.flags[tool.flags.index("-g")] = "-g0"
            HEADER.write_bytes(data)
            decision, cur = gate.checked(tool, SOURCE, HEADER, KEY, entry)
            results[case] = outcome(decision, base, cur)
            print(case, decision, results[case]["equivalent"], flush=True)
    return dict(format=1, images=images, cases=results, scripts={name: digest((HERE/name).read_bytes())
                for name in ("strict.py", "measure.py", "gate.py", "witnesses.py")})


if __name__ == "__main__":
    ref, trial, out = map(Path, sys.argv[1:])
    need(not out.exists(), "new report")
    report = run(ref.resolve(strict=True), trial.resolve(strict=True))
    with out.open("x") as f:
        json.dump(report, f, sort_keys=True, indent=2)
        f.write("\n")
