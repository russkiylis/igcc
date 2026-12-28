#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check source locations, built-ins and rejected QML prefixes without needing a Qt installation."""
from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from prepare import Branch, Job, HEADER, REFERENCE, compiler, digest, require
from inputs import HERE

HEAD = b"#pragma once\n#define FROM_HEADER __FILE__\nenum { common = 31 };\n"
TAIL = b"""const char* values[] = { __FILE__, __FILE_NAME__, __BASE_FILE__, FROM_HEADER };
int line = __LINE__;
int count = __COUNTER__;
int get() { return common + line + count; }
"""
BEFORE = b"// /qt/qml/Example/A.qml\n"+HEADER
LONG = b"// /qt/qml/Example/LongerName.qml\n"+HEADER
LEVELS = ("-std=c++17", "-std=c++23", "-std=c++26")
CASES = {
    "short": (BEFORE+TAIL, 0),
    "long": (LONG+TAIL, 0),
    "different-folder": (b"// /q/Item_1.qml\n"+HEADER+TAIL, 0),
    "long-banner": (b"// /"+b"T"*990+b".qml\n"+HEADER+TAIL, 0),
    "line": (LONG+b'#line 77 "caller.qml"\n'+TAIL, 0),
    "diagnostic": (LONG+b"#warning check\n"+TAIL, 0),
    "bad-code": (LONG+b"int data = ;\n", 1),
    "different-header": (LONG.replace(b"qqmlprivate", b"alternate")+TAIL, 125),
    "different-linenumber": (b"\n"+LONG+TAIL, 125),
    "directive": (b"#define REPLACED 1\n"+LONG+TAIL, 125),
    "splice": (LONG.replace(b".qml\n", b".qml\\\n")+TAIL, 125),
    "invalid-comment": (LONG.replace(b"Longer", b"??Longer")+TAIL, 125),
    "not-qml": (LONG.replace(b".qml\n", b".txt\n")+TAIL, 125),
    "no-include": (b"// /A.qml\n"+TAIL, 125),
    "recovery": (LONG+TAIL, 0),
}


def once(root, tool, level):
    headers = root/"QtQml"
    headers.mkdir()
    (headers/"qqmlprivate.h").write_bytes(HEAD)
    (headers/"alternate.h").write_bytes(HEAD.replace(b"31", b"32"))
    flags = [level, "-g0", "-O2", "-I.", "-fdiagnostics-color=never"]
    a = Job(root, root/"One_qml.cpp", root, flags, len(BEFORE), "One_qml.cpp.o")
    b = Job(root, root/"VeryLongerName_qml.cpp", root, flags, len(LONG), "VeryLongerName_qml.cpp.o")
    a.write(BEFORE+TAIL)
    rows = {}
    with Branch(a, tool) as parent:
        for name, (data, status) in CASES.items():
            b.write(data)
            test = parent.sibling(b.source)
            require(test.status == status, (name, test.status, test.diagnostics[-220:]))
            direct = b.direct(REFERENCE)
            if status == 125:
                require(not test.obj and not test.deps and b"igcc-resume:" in test.diagnostics, name)
            else:
                direct.check(test)
            rows[name] = dict(source=digest(data), direct=direct.signatures(), test=test.signatures())
        a.direct(REFERENCE).check(parent.sibling(a.source))
    return rows


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    data = dict(format=1, compiler=compiler(args.tool), reference=compiler(REFERENCE),
                script=digest((HERE/"boundary.py").read_bytes()), levels={})
    for level in LEVELS:
        with TemporaryDirectory() as tmp:
            data["levels"][level] = once(Path(tmp).resolve(), args.tool.absolute(), level)
            print(level, len(CASES), "cases")
    with args.output.open("x") as out:
        json.dump(data, out, indent=2, sort_keys=True)
        out.write("\n")
