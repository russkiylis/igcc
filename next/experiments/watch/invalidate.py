#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise a real change of meaning, including a newly successful include search."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from branch import Branch, HERE, Job, REFERENCE, compiler, digest, require

BASE = b"""#pragma once
#include <config.hpp>
#if __has_include("optional.hpp")
#include "optional.hpp"
#else
#define OPTIONAL 7
#endif
enum { common = CONFIG + OPTIONAL };
"""
PRIVATE = b"""#pragma once
#include "base.hpp"
enum { local = common + 4 };
"""
TAIL = b"""#include "tail.hpp"
#if __has_include("private-option.hpp")
#include "private-option.hpp"
#else
#define PRIVATE 3
#endif
"""
BODY = b"""int value() { return local + TAIL + PRIVATE + 1; }
#include "body.hpp"
int body() { return BODY; }
"""
LEVELS = ("-O0", "-O2")
# The last column is the expected direct compiler status.
SCENARIOS = {
    "body": ("ok", 0), "irrelevant": ("ok", 0), "body-include": ("ok", 0),
    "body-error": ("ok", 1), "body-warning": ("ok", 0),
    "main-prefix": ("source", 0),
    "private": ("search", 0), "private-option": ("search", 0),
    "private-tail": ("search", 0), "same-mtime": ("search", 0),
    "atomic": ("search", 0), "removed": ("search", 1),
    "optional": ("search", 0), "shadow": ("search", 0),
    "new-directory": ("search", 0), "retarget": ("search", 0),
    "original-private": ("search", 0), "pch-appears": ("search", 0),
}
A = b'#include "a.h"\n'
B = b'#include "second.h"\n'


def setup(root, level):
    for folder in ("first", "last"):
        (root/folder).mkdir()
    for name, content in {
        "a.h": PRIVATE, "second.h": PRIVATE, "base.hpp": BASE,
        "tail.hpp": b"#define TAIL 42\n", "body.hpp": b"#define BODY 17\n",
        "last/one.hpp": b"#define CONFIG 11\n", "last/two.hpp": b"#define CONFIG 91\n",
        "a.cpp": A+TAIL+BODY, "second.cpp": B+TAIL+BODY,
    }.items():
        (root/name).write_bytes(content)
    (root/"last/config.hpp").symlink_to("one.hpp")
    flags = ["-std=c++20", level, "-g0", "-fdiagnostics-color=never", "-frandom-seed=edits",
             "-Ifirst", "-Inot-created", "-Ilast"]
    return tuple(Job(root, root/file, root, flags, cut, "sample.o")
                 for file, cut in (("a.cpp", len(A)), ("second.cpp", len(B))))


def replace(p, data):
    tmp = p.with_name(p.name+".new")
    tmp.write_bytes(data)
    tmp.replace(p)


def modify(root, key):
    options = {
        "body": ("second.cpp", B+TAIL+BODY.replace(b"+ 1", b"+ 8")),
        "irrelevant": ("unrelated.hpp", b"invalid\n"),
        "body-include": ("body.hpp", b"#define BODY 22\n"),
        "body-error": ("second.cpp", B+TAIL+b"int error = ;\n"),
        "body-warning": ("second.cpp", B+TAIL+b"#warning check\n"+BODY),
        "main-prefix": ("second.cpp", B+b"#define PRIVATE_NEW 42\n"+TAIL+BODY.replace(b"+ 1", b"+ PRIVATE_NEW")),
        "private": ("second.h", PRIVATE.replace(b"+ 4", b"+ 5")),
        "original-private": ("a.h", PRIVATE.replace(b"+ 4", b"+ 5")),
        "private-option": ("private-option.hpp", b"#define PRIVATE 23\n"),
        "private-tail": ("tail.hpp", b"#define TAIL 82\n"),
        "optional": ("optional.hpp", b"#define OPTIONAL 47\n"),
        "shadow": ("first/config.hpp", b"#define CONFIG 24\n"),
        "atomic": ("last/one.hpp", b"#define CONFIG 87\n"),
    }
    if key in options:
        p, body = options[key]
        replace(root/p, body)
    elif key == "same-mtime":
        p = root/"last/one.hpp"
        old = p.stat()
        p.write_bytes(b"#define CONFIG 77\n")
        os.utime(p, ns=(old.st_atime_ns, old.st_mtime_ns))
        current = p.stat()
        require(current.st_size == old.st_size and current.st_mtime_ns == old.st_mtime_ns
                and current.st_ino == old.st_ino and current.st_ctime_ns != old.st_ctime_ns, "need ctime resolution")
    elif key == "new-directory":
        (root/"not-created").mkdir()
        (root/"not-created/config.hpp").write_text("#define CONFIG 27\n")
    elif key == "retarget":
        (root/"last/config.hpp").unlink()
        (root/"last/config.hpp").symlink_to("two.hpp")
    elif key == "removed":
        (root/"last/config.hpp").unlink()
    elif key == "pch-appears":
        (root/"a.h.gch").mkdir()
    else:
        raise ValueError(key)


def check_one(root, tool, key, level):
    first, second = setup(root, level)
    initial = second.direct(REFERENCE).success()
    rule, status = SCENARIOS[key]
    with Branch(first, tool) as parent:
        promoted = parent.promote(second.source, len(B+TAIL))
        require(promoted["status"] == 0, ("child unavailable", key))
        initial.check(parent.edit(second.source))
        modify(root, key)
        resumed = parent.edit(second.source)
        direct = second.direct(REFERENCE)
        require(direct.status == status, (key, direct.diagnostics[:300]))
        if rule == "ok":
            direct.check(resumed)
        else:
            error = b"include search changed" if rule == "search" else b"input changed before boundary"
            require(resumed.status == 125 and error in resumed.diagnostics and not resumed.obj,
                    (key, resumed.status, resumed.diagnostics[:160]))
        if key not in ("irrelevant", "body-warning", "pch-appears", "original-private"):
            require(initial.obj != direct.obj, ("uninformative edit", key))
        if key == "body-error":
            second.write(B+TAIL+BODY)
            initial.check(parent.edit(second.source))
        parent.leave()
        # The original parent must also reject changes visible before
        # the branch, but it may re-read a changed private header.
        base = parent.sibling(first.source)
        check = first.direct(REFERENCE)
        if key in ("same-mtime", "atomic", "removed", "optional", "shadow", "new-directory",
                   "retarget", "original-private", "pch-appears"):
            require(base.status == 125 and not base.obj and b"include search changed" in base.diagnostics,
                    ("bad root state", key, base.status))
        else:
            check.check(base)
    return dict(name=key, initial=initial.signatures(), edited=direct.signatures(),
                resumed=resumed.signatures(), root=base.signatures(), root_direct=check.signatures())


def run(tool):
    doc = dict(format=1, compiler=compiler(tool), reference=compiler(REFERENCE),
               script=digest(Path(__file__).read_bytes()), levels={})
    for level in LEVELS:
        doc["levels"][level] = rows = []
        for key in SCENARIOS:
            with TemporaryDirectory() as tmp:
                row = check_one(Path(tmp).resolve(), tool, key, level)
                rows.append(row)
        print(level, len(rows), "cases verified", flush=True)
    return doc


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    require(not args.output.exists(), "output exists")
    doc = run(args.tool.absolute())
    with args.output.open("x") as out:
        json.dump(doc, out, sort_keys=True, indent=2)
        out.write("\n")
