#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check diagnostic bytes and machine-readable repairs across six flag sets."""
from audit import measure, options, require
from regress import jobs as focused

MODES = {
    "color": ("-fdiagnostics-color=always",),
    "plain": ("-fdiagnostics-plain-output",),
    "fixits": ("-fdiagnostics-parseable-fixits","-fno-diagnostics-show-caret"),
    "patch": ("-fdiagnostics-generate-patch",),
    "limit": ("-fmax-errors=1",),
    "warnings": ("-Werror","-Wshadow","-Wextra","-Wall"),
}
DIALECTS = ("-std=c++98","-std=gnu++20","-std=gnu++26")
FIX = b'fix-it:"case.cc":{1:23-1:23}:";"\n'
CHANGE = (b"-struct Primary { int a int b; int next; };\n"
          b"+struct Primary { int a; int b; int next; };\n")


def jobs():
    for mode, flags in MODES.items():
        for name, text, opts in focused():
            if name.startswith("recover/") and opts[0] in DIALECTS:
                yield mode+"/"+name, text, (*opts,*flags)


def check(name, reference, counts):
    status, diagnostic, *_ = reference
    require(status == 1 and b"error:" in diagnostic,name+" missed error")
    mode = name.split("/")[0]
    if mode == "limit":
        require(b"-fmax-errors=1" in diagnostic and b"continued.cc:710:" not in diagnostic,
                name+" error limit")
    else:
        require(b"continued.cc:710:" in diagnostic,name+" missing second location")
    if mode == "color":
        require(b"\x1b[" in diagnostic,name+" color")
    if mode == "plain":
        require(b"\x1b[" not in diagnostic,name+" plain")
    if mode == "fixits" and "/semicolon-" in name:
        require(FIX in diagnostic,name+" fix-it coordinates or text")
    if mode == "patch" and "/semicolon-" in name:
        require(b"--- case.cc\n+++ case.cc\n@@" in diagnostic and CHANGE in diagnostic,
                name+" patch changed")


if __name__ == "__main__":
    measure(options().parse_args(),list(jobs()),check)
