# SPDX-License-Identifier: GPL-3.0-or-later
"""Known inputs and a fixed sequence of fresh edits after the last include."""
from branch import digest, require

EDITS = {
    "findkeyoperation.cpp": (b"find a key in the settings", b"return 0;"),
    "getoperation.cpp": (b"get settings from configuration", b"return 0;"),
    "rmdeviceoperation.cpp": (b"remove a Device", b"return 2;"),
    "addkitoperation.cpp": (b"add a Kit", b"return 2;"),
}


def change(data, a, b):
    require(data.count(a) == 1 and a != b, ("unexpected source", a))
    return data.replace(a, b)


def sequence(original, filename):
    help_text, result = EDITS[filename]
    cut = original.index(b"Q_LOGGING_CATEGORY(")
    require(b"#include " not in original[cut:] and original[cut-1:cut] == b"\n", "include boundary")
    wording = change(original, b'"'+help_text+b'"', b'"'+help_text+b' (local)"')
    logging = change(wording, b"QtWarningMsg)", b"QtCriticalMsg)")
    code = change(logging, result, b"return 3;")
    amended = change(code, b' (local)"', b' in this profile"')
    versions = dict(wording=wording, logging=logging, status=code, amend=amended)
    require(all(d[:cut] == original[:cut] for d in versions.values())
            and len(set(versions.values()) | {original}) == 5, "edit plan")
    return cut, versions


def identity(path):
    data = path.read_bytes()
    cut, versions = sequence(data, path.name)
    return dict(source=digest(data), cut=cut, header=digest(path.with_suffix(".h").read_bytes()),
                edits={k: digest(v) for k, v in versions.items()})
