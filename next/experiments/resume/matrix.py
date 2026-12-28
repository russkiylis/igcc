#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Differential tests after the speed screen, including diagnostics and refusals."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory

from cases import ROOT
from driver import Job, Parent, compiler, digest, require, run
from screen import fingerprints

sys.path.insert(0, str(ROOT/"tests"))
import dialects

FLAGS = ["-fdiagnostics-color=never", "-fmessage-length=0", "-frandom-seed=resume"]
HEADERS = ROOT/"tests/standards"
OPT_SHA = "4f2ce8e203572397aed66e9bd7f5d179b42ab788543a42ec84832f2ceae6332a"
DIALECTS = dialects.CASES | {"default": ([], 202002, False)}
PREFIX = b'#include "base.hpp"\n'
HEADER = b"""#pragma once
#define DOUBLE(x) ((x) + (x))
#define PLUS(a, b) ((a) + (b))
enum { first_count = __COUNTER__ };
namespace api {
template <class T, int N = 1>
constexpr T gain(T x) { return N*x; }
struct Message { int id; long offset; };
}
"""
# Invalid, then valid, in the same parent. A worker never handles a second edit.
EDGES = {
    "simple": b"int f() { return api::gain(11); }\n",
    "macro": b"#define SCALE 21\nint f() { return DOUBLE(SCALE); }\n",
    "counter": b"static_assert(__COUNTER__ == first_count + 1);\nint t = __COUNTER__;\n",
    "line": b"static_assert(__LINE__ == 2);\n#line 107 \"demo.hpp\"\nint n = __LINE__;\n",
    "paths": b"const char* names[] = {__FILE__, __BASE_FILE__, __FILE_NAME__, __TIME__, __DATE__, __TIMESTAMP__};\n",
    "crlf": b"int n = 3; \\\r\n int k = n + 7;\r\n",
    "eof": b"int n = PLUS(1, 2);",
    "empty": b"",
    "comments": b"/* first line\n still a comment */\n// nothing left",
    "extra": b'#include "also.hpp"\nint f() { return next(); }\n',
    "late-macro": b"#undef DOUBLE\n#define DOUBLE(x) 3*(x)\nint q = DOUBLE(3);\n",
    "raw": b'const char s[] = R"arg(abc\n/*not a comment*/\n) arg)arg";\n',
    "raw-data": b"unsigned char bytes[] = {" + b",".join(str(i % 256).encode() for i in range(520)) + b"};\n",
    "utf8": 'int тёплый(int x) { return x + 37; }\n'.encode(),
    "attributes": b"[[nodiscard]] int value(int x) { return x; }\nint n = value(6);\n",
    "pack": b"#pragma pack(push, 1)\nstruct X {char c; int i;};\n#pragma pack(pop)\nstatic_assert(sizeof(X)==5);\n",
    "push-options": b'#pragma GCC push_options\n#pragma GCC optimize("O2")\nint sum(int n) {return n+n;}\n#pragma GCC pop_options\n',
    "source-location": b"#include <source_location>\nconstexpr auto l = std::source_location::current();\nint line = l.line();\n",
    "templates": b"template<class T> concept Add = requires(T t){ t+t; };\ntemplate<Add T> auto twice(T x){ return x+x; }\nint f() {return twice(23);}\n",
    "warning": b'#warning diagnostic-message\nint f() { return 1; }\n',
    "unused": b"static int never_called() { return 0; }\n",
    "fixit": b"int f() { int other=2; return othre; }\n",
    "macro-error": b"#define BROKEN(name) int f() {return name;}\nBROKEN(oops)\n",
    "include-error": b'#include "not-found-igcc-resume.hpp"\n',
    "uncaught": b"#if 1\nint n = 9;\n",
    "error": b"int f( {return 1;}\n",
    "recovery": b"static_assert(__COUNTER__ == 1);\nint f() { return api::gain<int, 7>(6); }\n",
}
ERRORS = {"fixit", "macro-error", "include-error", "uncaught", "error"}


def compare(name, parent, job, reference, expected, source):
    job.write(source)
    warm = parent.compile()
    direct = job.direct(reference)
    require((direct.status == 0) == expected, f"{name} control failure: {direct.diagnostics[-600:]!r}")
    if expected:
        direct.success()
    else:
        require(direct.status == 1 and not direct.obj and direct.diagnostics, "bad negative control")
    try:
        direct.check(warm)
    except ValueError as exc:
        raise ValueError((name, str(exc))) from exc
    return dict(name=name, source=digest(source), direct=direct.signatures(), resume=warm.signatures())


def mode_test(tmp, tool, reference, mode):
    flags, language, strict = DIALECTS[mode]
    flags = [*flags, *FLAGS, "-Wall", "-Wextra", "-O1", "-g", "-fvisibility=hidden",
             "-fvisibility-inlines-hidden"]
    data = (HEADERS/"probe.cpp").read_bytes()
    cut = data.index(b"\ntemplate<class T>")
    job = Job(tmp, tmp/"probe.cpp", tmp, flags, cut)
    job.write(data)
    versions = [
        ("original", data, True),
        ("edit", data.replace(b'std::string("gcc")', b'std::string("gcc-edited")'), True),
        ("error", data[:cut] + (HEADERS/"error.cpp").read_bytes(), False),
        ("recovery", data, True),
    ]
    rows = []
    with Parent(job, tool) as parent:
        for name, body, ok in versions:
            rows.append(compare(name, parent, job, reference, ok, body))
        require(rows[0]["resume"] == rows[-1]["resume"] and
                rows[1]["resume"]["obj"] != rows[0]["resume"]["obj"], mode + " stale edit")
        # Run the resumed object (the reference just overwrote the previous one).
        job.write(data)
        live = parent.compile().success()
        require(live.signatures() == rows[-1]["resume"], mode + " repeated edit")
        exe = tmp/"test"
        link = run([reference, *flags, job.obj, "library.cpp", "-o", exe], tmp)
        require(not link.returncode, link.stderr[-400:])
        result = run([exe], tmp)
        expect = f"{language} {int(strict)} 42 igcc\n".encode()
        require(result.returncode == 0 and result.stdout == expect and not result.stderr,
                (mode, result.returncode, result.stdout, result.stderr[-250:]))
    return dict(mode=mode, rows=rows, run=expect.decode().strip())


def edge_test(tmp, tool, reference, level):
    (tmp/"base.hpp").write_bytes(HEADER)
    (tmp/"also.hpp").write_bytes(b"inline int next() { return 9; }\n")
    flags = [*FLAGS, "-std=c++20", "-Wall", "-Wextra", *level.split()]
    job = Job(tmp, tmp/"source.cpp", tmp, flags, len(PREFIX))
    job.write(PREFIX + EDGES["simple"])
    rows = []
    with Parent(job, tool) as parent:
        for name, body in EDGES.items():
            rows.append(compare(name, parent, job, reference, name not in ERRORS, PREFIX + body))
        # These must never return a successful stale result.
        for name, src in (("prefix", PREFIX.replace(b"base", b"also") + EDGES["simple"]),
                          ("short", b"int n;\n"), ("limit", PREFIX + b";\n" * 200000)):
            job.write(src)
            r = parent.compile()
            require(r.status == 125 and r.diagnostics.startswith(b"igcc-resume:") and not r.obj,
                    (name, r.signatures()))
            rows.append(dict(name=name, source=digest(src), resume=r.signatures()))
        last = compare("after-refusal", parent, job, reference, True, PREFIX + EDGES["simple"])
        require(last["resume"] == rows[0]["resume"], "refusal contaminated parent")
        rows.append(last)
    return dict(level=level, rows=rows)


def measure(args):
    tool, ref = args.tool.absolute(), args.reference.absolute()
    require(not args.output.exists(), "output exists")
    doc = dict(format=1, compiler=compiler(tool), reference=compiler(ref), scripts=fingerprints(),
               matrix=digest(Path(__file__).read_bytes()), inputs=dialects.inputs(),
               edges=[], dialects=[])
    raw = (args.source/"gcc/c-family/c.opt").read_bytes()
    require(digest(raw) == OPT_SHA and
            set(re.findall(r"^std=(\S*\+\+\S+)$", raw.decode(), re.M)) == set(dialects.DIALECTS),
            "update GCC dialect mapping")
    with TemporaryDirectory() as scratch:
        tmp = Path(scratch).resolve()
        for file in dialects.INPUTS:
            shutil.copyfile(HEADERS/file, tmp/file)
        if not args.only or args.only == "edges":
            for level in ("-O0", "-O0 -g", "-Og -g", "-O2"):
                doc["edges"].append(edge_test(tmp, tool, ref, level))
                print("verified", level, flush=True)
        if not args.only or args.only == "dialects":
            for mode in DIALECTS:
                doc["dialects"].append(mode_test(tmp, tool, ref, mode))
                print("verified", mode, flush=True)
    encoded = (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode()
    with args.output.open("xb") as stream:
        stream.write(gzip.compress(encoded, mtime=0))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("reference", type=Path)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--only", choices=("edges", "dialects"))
    measure(cli.parse_args())
