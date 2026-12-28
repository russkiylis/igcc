#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Find counterexamples at the split, including valid but unsafe prefixes."""
from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from driver import Job, Parent, compiler, digest, require
from matrix import FLAGS

HEAD = b'#include "head.hpp"\n'
TRIALS = {
    # (fixed header, extra fixed main-file text, mutable suffix)
    "normal": (b"inline int twice(int n){return 2*n;}\n", b"", b"int a=twice(7);\n"),
    "warning": (b"#warning a fixed header\nstruct X{};\n", b"", b"#warning a body\nint a;\n"),
    "ignored": (b'#pragma GCC diagnostic push\n#pragma GCC diagnostic ignored "-Wunused-variable"\n'
                b"struct X{};\n", b"", b"int f(){ int unused; return 0; }\n#pragma GCC diagnostic pop\n"),
    "push-only": (b"#pragma GCC push_options\nstruct X{};\n", b"", b"#pragma GCC pop_options\nint n;\n"),
    "pragma-opt": (b'#pragma GCC push_options\n#pragma GCC optimize("O2")\nstruct X{};\n',
                   b"", b"int f(int x){return x*4;}\n#pragma GCC pop_options\nint i;\n"),
    "pragma-macro": (b'#pragma GCC push_options\n#pragma GCC optimize("O0")\nstruct X{};\n',
                     b"", b"#ifdef __OPTIMIZE__\nint h=16;\n#else\nint h=5;\n#endif\n#pragma GCC pop_options\n"),
    "pragma-pack": (b"#pragma pack(push,1)\nstruct X{char c; int i;};\n",
                    b"", b"struct Y{char c; int i;};\nint n=sizeof(X)+sizeof(Y);\n#pragma pack(pop)\n"),
    "line": (b"struct X{};\n", b'#line 302 "logical.cpp"\n', b"int n=__LINE__; const char *p=__FILE__;\n"),
    "conditional": (b"struct X{};\n", b"#if 1\n", b"int n=1;\n#endif\n"),
    "skipped": (b"struct X{};\n", b"#if 0\n", b"bad name\n#endif\nint n=3;\n"),
    "unfinished": (b"namespace inner { struct X{};\n", b"", b"int n=1; }\n"),
    "missing-semicolon": (b"struct X{}\n", b"", b"; int n=22;\n"),
    "partial-sum": (b"int f(){ return 40+\n", b"", b"2; }\n"),
    "continuation": (b"struct X{};\n", b"#define NUM 41 + \\\n", b"1\nint i=NUM;\n"),
    "raw-string": (b"struct X{};\n", b'const char *s=R"Q(data\n', b'text)Q";\n'),
    "comment": (b"struct X{};\n", b"/* continue\n", b"here */\nint z=4;\n"),
    "template": (b"template<class T> struct S {T t;};\n", b"", b"template struct S<int>;\nS<int> n;\n"),
    "extern-c": (b'extern "C" int x;\n', b"", b"int x=9;\n"),
    "push-macro": (b'#define N 7\n#pragma push_macro("N")\n#undef N\nstruct X{};\n',
                   b"", b'#pragma pop_macro("N")\nint i=N;\n'),
    "literal-concat": (b'const char* p="header"\n', b"", b'"body";\n'),
    "timestamp": (b"struct X{};\n", b"const char* time=__TIMESTAMP__;\n", b"int k;\n"),
    "has-include": (b"#if __has_include(\"missing.hpp\")\n#error should be absent\n#endif\nstruct X{};\n",
                    b"", b"int k;\n"),
    "diagnostic-order": (b"[[deprecated]] inline int first(){return 1;}\ninline int a=first();\n",
                         b"", b"#warning next\nint b;\n"),
    "missing-arg": (b"#define CALL(x) int n=x;\nstruct X{};\n", b"CALL(\n", b"42)\n"),
    "fallthrough": (b"struct X{};\n", b"", b"int g(int n){ switch(n){case 0: n++; [[fallthrough]]; default: return n;} }\n"),
}


def test(tmp, tool, ref, level, item):
    name, (header, extra, suffix) = item
    (tmp/"head.hpp").write_bytes(header)
    pre = HEAD+extra
    job = Job(tmp, tmp/"in.cpp", tmp, [*FLAGS, "-Wall", "-Wextra", "-std=c++20", level], len(pre))
    job.write(pre+suffix)
    direct = job.direct(ref)
    direct.success()
    row = dict(name=name, level=level, direct=direct.signatures())
    try:
        with Parent(job, tool) as parent:
            r = parent.compile()
            row["resume"] = r.signatures()
            if r.status == 125:
                row["reject"] = "request"
            elif direct.signatures() != r.signatures():
                row["different"] = [k for k, v in direct.signatures().items() if r.signatures()[k] != v]
                print("different", name, level, row["different"], flush=True)
            else:
                row["match"] = True
    except ValueError as e:
        if "igcc-resume: " not in str(e):
            raise
        row["reject"] = "preparation"
    return row


def measure(tool, ref):
    with TemporaryDirectory() as path:
        rows = [test(Path(path).resolve(), tool, ref, level, item)
                for level in ("-O0", "-O2") for item in TRIALS.items()]
    print("matches", sum("match" in row for row in rows),
          "rejected", sum("reject" in row for row in rows),
          "different", sum("different" in row for row in rows))
    return dict(compiler=compiler(tool), reference=compiler(ref),
                script=digest(Path(__file__).read_bytes()), rows=rows)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("tool", type=Path)
    p.add_argument("reference", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    require(not args.output.exists(), "new output required")
    doc = measure(args.tool.absolute(), args.reference.absolute())
    with args.output.open("x") as stream:
        json.dump(doc, stream, indent=2, sort_keys=True)
        stream.write("\n")
    require(not any("different" in row for row in doc["rows"]), "unsafe cut(s)")
