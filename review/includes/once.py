#!/usr/bin/env python3
"""Differential tests for the once-only chain, independently of the diagnostic patch."""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import sys
import tempfile

sys.dont_write_bytecode = True
from deferred import MAIN, cases, digest, invoke, select

STAMP = 1700000000
DEFAULT = ("-iquote", "quotes", "-I", "inc", "-I", "inc2")


@dataclass
class Sample:
    name: str
    root: Path
    options: tuple = DEFAULT
    expected: int = 0


def sample(root, name, body, files, **kwargs):
    wd = root/name
    wd.mkdir()
    for d in ("quotes", "inc", "inc2"):
        (wd/d).mkdir()
    for path, contents in files.items():
        (wd/path).parent.mkdir(parents=True, exist_ok=True)
        (wd/path).write_text(contents)
        os.utime(wd/path, (STAMP, STAMP))
    (wd/"test.cc").write_text(body.replace("@ABS@", str(wd)) + MAIN)
    return Sample(name, wd, **kwargs)


def suite(root):
    for c in cases():
        wd = root/c.name
        c.prepare(wd)
        yield Sample(c.name, wd, expected=int(bool(c.before)))
    guarded = "#pragma once\n#pragma once\n#ifdef SEEN\n#error repeated\n#endif\n#define SEEN 1\n"
    old = "#ifdef OLD\n#error old_repeated\n#endif\n#define OLD 1\n"
    plain = "/* unguarded */\n"
    end = "#if SEEN != 1\n#error never_seen\n#endif\n"
    chain = "#include <a.h>\n#include <b.h>\n"+end
    for kind in ("hardlink", "symlink", "copy", "absolute", "case"):
        test = sample(root, "alias-"+kind,
                      chain.replace("<b.h>", '"@ABS@/inc/a.h"' if kind == "absolute" else
                                    "<A.h>" if kind == "case" else "<b.h>"), {"inc/a.h": guarded})
        a, b = test.root/"inc/a.h", test.root/"inc/b.h"
        if kind == "hardlink":
            os.link(a, b)
        elif kind == "symlink":
            b.symlink_to("a.h")
        elif kind == "case":
            alternate = b.with_name("A.h")
            if not alternate.exists():
                os.link(a, alternate)
        elif kind == "copy":
            b.write_bytes(a.read_bytes())
            os.utime(b, (STAMP, STAMP))
        yield test
    yield sample(root, "same-stat-different-bytes", "#include <a.h>\n#include <b.h>\n"
                 "#if AA != 1 || BB != 1\n#error lost_distinct\n#endif\n",
                 {"inc/a.h": "#pragma once\n#define AA 1\n", "inc/b.h": "#pragma once\n#define BB 1\n"})
    repeat = "#pragma once\n#ifdef SEEN\n#define AGAIN 1\n#endif\n#define SEEN 1\n"
    different = sample(root, "different-date", chain+"#ifndef AGAIN\n#error lost_second\n#endif\n",
                       {"inc/a.h": repeat, "inc/b.h": repeat})
    os.utime(different.root/"inc/b.h", (STAMP+3, STAMP+3))
    yield different
    yield sample(root, "late-and-repeated",
                 "#include <a.h>\n#include <./a.h>\n#include <./b.h>\n"+end,
                 {"inc/a.h": "#include <b.h>\n#include <plain.h>\n"+guarded,
                  "inc/b.h": "#include <deep.h>\n#pragma once\n"+old, "inc/deep.h": "#pragma once\n",
                  "inc/plain.h": plain})
    yield sample(root, "import-ordinary-alias",
                 "#include <a.h>\n#include <p.h>\n#import <./a.h>\n#include <./a.h>\n",
                 {"inc/a.h": old, "inc/p.h": plain})
    yield sample(root, "import-after-guard",
                 "#include <a.h>\n#include <p.h>\n#import <a.h>\n#undef GUARD\n#include <a.h>\n",
                 {"inc/a.h": "#ifndef GUARD\n#define GUARD\n"+old+"#endif\n", "inc/p.h": plain})
    yield sample(root, "preopened-late", "#if !__has_include(<a.h>)\n#error absent\n#endif\n"
                 "#include <p.h>\n#include <p2.h>\n#include <a.h>\n#include <./a.h>\n"+end,
                 {"inc/a.h": guarded, "inc/p.h": "#pragma once\n", "inc/p2.h": plain})
    yield sample(root, "alias-while-stacked", "#include <a.h>\n"+end,
                 {"inc/a.h": guarded+"#include <./a.h>\n"})
    test = sample(root, "directory-first", "#include <a.h>\n"+end, {"inc2/a.h": guarded})
    (test.root/"inc/a.h").mkdir()
    yield test
    yield sample(root, "non-directory", "#include <a/a.h>\n"+end,
                 {"inc/a": plain, "inc2/a/a.h": guarded}, options=("-I", "inc", "-I", "inc2"))
    for first in (1, 2):
        order = ("inc", "inc2") if first == 1 else ("inc2", "inc")
        yield sample(root, "order-"+str(first), "#include <a.h>\n#if SEEN != "+str(first)+
                     "\n#error wrong_first\n#endif\n",
                     {d+"/a.h": f"#pragma once\n#define SEEN {i}\n" for i, d in enumerate(("inc", "inc2"), 1)},
                     options=("-I", order[0], "-I", order[1]))


def more(root):
    # GNU realpath shortens the absolute name, changing the parent for "sibling.h".
    sys = root/"canonical"
    case = sample(root, "canonical", '#include <long-alias-igcc.h>\nint value = ANSWER;\n',
                  {"inc/h.h": '#include "sibling.h"\nconst char *file = __FILE__;\n',
                   "inc/sibling.h": "#define ANSWER 11\n", "inc2/sibling.h": "#define ANSWER 29\n"})
    (sys/"inc2/long-alias-igcc.h").symlink_to("../inc/h.h")
    for name, flag in (("canonical", "-fcanonical-system-headers"),
                       ("lexical", "-fno-canonical-system-headers")):
        yield Sample(name, case.root, options=("-isystem", str(sys/"inc2"), flag))
    change = sample(root, "rewrite", "#include <item.h>\nint value = ANSWER;\n",
                    {"inc/item.h": "#pragma once\n#define ANSWER 11\n"})
    yield Sample("rewrite-first", change.root)
    h = change.root/"inc/item.h"
    before = h.stat()
    h.write_text("#pragma once\n#define ANSWER 29\n")
    os.utime(h, (STAMP, STAMP))
    after = h.stat()
    if (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
        raise ValueError("rewrite control changed inode, size or mtime")
    yield Sample("rewrite-second", change.root)


def check(s, driver, env, options):
    flags = [driver, "-std=c++17", "-nostdinc", "-nostdinc++", "-fdiagnostics-plain-output",
             "-Wno-deprecated", "-Wno-cpp", *s.options]
    row = {}
    for mode, args in options.items():
        p = invoke([*flags, *args, "test.cc"], s.root, env)
        if p.returncode != s.expected or b"internal compiler error" in p.stderr:
            raise ValueError((s.name, mode, p.returncode, digest(p.stderr)))
        if s.expected and b"No such file or directory" not in p.stderr:
            raise ValueError((s.name, mode, "missing diagnostic"))
        row[mode] = dict(code=p.returncode, out=digest(p.stdout), err=digest(p.stderr))
        if mode == "preprocess" and not s.expected:
            row[mode]["dependencies"] = digest((s.root/"unit.d").read_bytes())
            if s.name in ("canonical", "lexical", "rewrite-first", "rewrite-second"):
                source = re.sub(rb"^#.*$", b"", p.stdout, flags=re.M)
                value = int(re.search(rb"int value =\s*(\d+)\s*;", source)[1])
                if value != (11 if s.name in ("canonical", "rewrite-first") else 29):
                    raise ValueError((s.name, value))
                row[mode]["value"] = value
    return row


def pch(root, driver, env):
    root.mkdir()
    (root/"a.h").write_text("#pragma once\n#ifdef USED\n#error repeated\n#endif\n#define USED 1\n")
    (root/"pre.h").write_text('#include "a.h"\n')
    (root/"test.cc").write_text('#include "./a.h"\n#if USED != 1\n#error missing\n#endif\n'+MAIN)
    flags = [driver, "-std=c++17", "-nostdinc", "-nostdinc++", "-fdiagnostics-plain-output"]
    build = invoke([*flags, "-x", "c++-header", "pre.h", "-o", "pre.h.gch"], root, env)
    use = invoke([*flags, "-H", "-include", "pre.h", "-fsyntax-only", "test.cc"], root, env)
    if build.returncode or use.returncode or not re.search(rb"^! .*pre\.h\.gch$", use.stderr, re.M):
        raise ValueError(("PCH was not consumed", build.returncode, use.returncode, digest(use.stderr)))
    return dict(build=digest(build.stderr), use=digest(use.stderr))


def run(args, root):
    driver = args.driver.absolute()
    modes = dict(preprocess=["-E", "-H", "-MD", "-MF", "unit.d", "-MT", "unit.o"], syntax=["-fsyntax-only"])
    report = dict(modes=modes, tools={}, rows={})
    envs = {}
    for label, folder in (("before", args.base), ("after", args.candidate)):
        if label == "after" and folder is None:
            continue
        envs[label], report["tools"][label] = select(driver, "cc1plus", folder, root)
    if len(envs) == 2 and report["tools"]["before"]["frontend_sha256"] == report["tools"]["after"]["frontend_sha256"]:
        raise ValueError("identical frontend files")
    for source in (suite(root), more(root)):
        for s in source:
            rows = {key: check(s, driver, env, modes) for key, env in envs.items()}
            if any(row != rows["before"] for row in rows.values()):
                raise ValueError((s.name, "changed bytes"))
            report["rows"][s.name] = rows["before"]
    report["pch"] = {key: pch(root/("pch-"+key), driver, env) for key, env in envs.items()}
    if len(envs) == 2 and report["pch"]["before"] != report["pch"]["after"]:
        raise ValueError("PCH diagnostics changed")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, help="reference cc1plus directory")
    parser.add_argument("--candidate", type=Path, help="experimental cc1plus directory")
    parser.add_argument("--driver", type=Path, default=Path("/usr/bin/g++-14"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="igcc-once-") as td:
        report = run(args, Path(td).resolve())
    with args.output.open("x") as out:
        json.dump(report, out, indent=2, sort_keys=True)
        out.write("\n")
    print(len(report["rows"]), "inputs x 2 modes plus PCH,",
          "reference and candidate" if args.candidate else "reference only")
