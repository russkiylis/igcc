#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Small first-use and mutation witnesses. Always compile both revisions."""
from contextlib import chdir
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from check import TRACE, checked, digest, gate, invoke, need, pair, record, save
from strict import DEBUG, EXTRA, HEADER, INPUT, KEY
from witnesses import CASES, SOURCE

MORE = {
    "ordinary": "int result = QT_FEATURE_example;",
    "repeated-use": "int result = QT_FEATURE_example + QT_FEATURE_example;",
    "defined-expr": "#if defined(QT_FEATURE_example)\nint yes;\n#endif",
    "ifndef": "#ifndef QT_FEATURE_example\nint no;\n#endif\nint yes;",
    "stack": '#pragma push_macro("QT_FEATURE_example")\n#pragma pop_macro("QT_FEATURE_example")\nint x;',
    "prior-test": "int result;",
    "inactive": "#if 0\nint result = QT_FEATURE_example;\n#endif\nint yes;",
}


def run(ref, trial, out):
    images = {"base": digest(ref.read_bytes()), "trace": digest(trial.read_bytes())}
    need(images["base"] != images["trace"], "independent compiler")
    results = {}
    for case, body in (CASES | EXTRA | MORE).items():
        with TemporaryDirectory(dir=trial.parent) as tmp, chdir(tmp):
            tool = SimpleNamespace(ref=ref, trial=trial, identities=images,
                env=dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000"),
                flags=[*gate.BASIC, DEBUG.get(case, "-g"), "-Werror", "-frandom-seed=features"])
            prefix = "#ifdef QT_FEATURE_sharedmemory\n#error unexpected\n#endif\n" if case=="prior-test" else ""
            SOURCE.write_text(prefix+'#include "qtcore-config.h"\n'+body.replace("example", "sharedmemory")+'\n')
            HEADER.write_bytes(INPUT)
            disabled = invoke(tool, trial, SOURCE)
            need(not any(Path(p).exists() for p in (TRACE, "events", "search")), "default trace")
            base = pair(tool, SOURCE)
            need(base[:4] == disabled and not base[0] and not base[1], "baseline")
            entry = record(tool, SOURCE, HEADER, KEY, base)
            data = gate.switch(INPUT, KEY)
            if case == "second-edit":
                data = gate.switch(data, b"QT_FEATURE_permissions")
            if case == "optional":
                Path("optional.h").write_text("// now present\n")
            if case == "action":
                tool.flags[tool.flags.index("-g")] = "-g0"
            HEADER.write_bytes(data)
            row = results[case] = checked(tool, SOURCE, HEADER, KEY, entry, base)
            print(case, row["before"], row["after"], row["decision"], row["equivalent"], flush=True)
    save(out, tool, "small.py", results)


if __name__ == "__main__":
    ref, trial, out = map(Path, sys.argv[1:])
    need(not out.exists(), "new report")
    run(ref.resolve(strict=True), trial.resolve(strict=True), out)
