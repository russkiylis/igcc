#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check diagnostics and output on both lexer paths against an independent cc1plus."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from run import SUITE

EXPERIMENTS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(EXPERIMENTS), str(EXPERIMENTS / "tokenbuffer")]
from tokenbuffer.check import inputs


def extra():
    yield True, '#line 132 "mapped.cc"\n#ident "me"\nextern "C"{int f();}\nint g(){return f();}\n', []
    yield True, '#define K(x) x ## _id\n#define N(x) (x)\nint K(foo) = N(0);\n', []
    yield True, '#include "extern.h"\nint g() {return f();}\n', []
    yield True, '#include "warn.h"\nint g() {return f();}\n', ["-Wunknown-pragmas"]
    yield True, 'const char *s="a" "b"; auto w=U"x"; auto c=u8\'c\';\n', []
    yield True, 'int data<:3:> = <% 1 , 2 , 3 %>; int f(){return data<:0:>;}\n', []
    yield True, '#define PRAGMA _Pragma("igcc test")\nPRAGMA\nint z;\n', ["-Wunknown-pragmas"]
    yield True, ('#if __has_builtin(__builtin_expect) && __has_cpp_attribute(maybe_unused)\n'
                 '[[maybe_unused]] int x;\n#endif\n'), []
    yield True, 'constexpr unsigned long long operator ""_q(unsigned long long n){return n;} auto x=42_q;\n', []
    yield True, ('#pragma GCC diagnostic push\n#pragma GCC diagnostic ignored "-Wunused-variable"\n'
                 'void h(){int unused;}\n#pragma GCC diagnostic pop\n'), []
    yield True, '#pragma GCC target("sse4.2")\nint x;\n#pragma GCC reset_options\n', []
    yield True, '#define A 5\nint x=A;\n#undef A\n', ["-g3"]
    yield True, '#define A 5\nint x=A;\n#undef A\n', ["-fmodules-ts"]
    yield True, 'int constexpr; int z=constexpr;\n', ["-std=c++98", "-Wc++11-compat"]
    yield True, 'int concept; int z=concept;\n', ["-std=c++17", "-Wc++20-compat"]
    yield True, ('int f(int x){ switch(x){case 1: ++x; /* fall through */ '
                 'default: return x;} }\n'), ["-Wimplicit-fallthrough=3"]
    yield True, ('#pragma pack(push,1)\nstruct S{char c;int x;};\n#pragma pack(pop)\n'
                 'static_assert(sizeof(S)==5);\n'), []
    yield True, '#include "pre.h"\nint g() {return f();}\n', ["-std=c++26"]
    yield True, ('static const unsigned char data[]={\n#embed "bin.dat"\n};\n'
                 'static_assert(sizeof(data)==2048);\n'), ["-std=c++26"]
    for text in (
        'int @x;\n', 'int x=1 ## 1;\n', 'int #x;\n', 'int x=,;\n', 'int f(){return 4 +\n',
        'int x=123no;\n', 'const char *s="oops;\n', '<<<<<<< mine\nint f;\n=======\nint x;\n>>>>>>> theirs\n',
        '#if __has_builtin((x))\n#endif\n', '#define M(x) x\nint z = M(undeclared);\n',
    ):
        yield False, text, []


def run(image, mode, args, work):
    env = dict(LC_ALL="C", TMPDIR=str(work), PATH="/usr/bin:/bin", SOURCE_DATE_EPOCH="1750000000")
    if mode is not None:
        env[SUITE.selector] = str(mode)
    products = [work / "probe.s", work / "probe.d"]
    for out in products:
        out.unlink(missing_ok=True)
    p = subprocess.run([image, *args], env=env, cwd=work, capture_output=True, timeout=60)
    err = p.stderr
    if mode is not None:
        mark = SUITE.marker + str(mode).encode() + b"\n"
        if err.count(mark) != 1 or err.count(SUITE.marker) != 1:
            raise ValueError(("invalid selector", mode, err[:400]))
        err = err.replace(mark, b"")
    if p.returncode not in (0, 1) or b"internal compiler error" in err:
        raise ValueError(("compilation failed", err[:300]))
    if p.returncode == 0 and any(not f.stat().st_size for f in products):
        raise ValueError("missing product")
    return (p.returncode, p.stdout, err,
            *(sha256(f.read_bytes()).hexdigest() if f.is_file() else None for f in products))


def check(base, image, work):
    for header in ["extern.h", "pre.h", "warn.h"]:
        pragma = "#pragma igcc test\n" if header == "warn.h" else ""
        (work / header).write_text(pragma + 'extern "C" int f();\n')
    (work / "bin.dat").write_bytes(bytes(range(256)) * 8)
    cases = list(extra()) + [(good, body, []) for good, body in inputs()]
    for i, (good, body, more) in enumerate(cases, 1):
        (work / "probe.cc").write_text(body)
        args = ["-quiet", "-std=gnu++20", "-nostdinc", "-Wall", "-O2", "-frandom-seed=1",
                "-MD", "probe.d", "-MT", "probe.o", *more, "probe.cc", "-o", "probe.s"]
        baseline = run(base, None, args, work)
        if bool(baseline[0]) == good:
            raise ValueError(("unexpected baseline status", i, baseline[2][:220]))
        for mode in (0, 1):
            if run(image, mode, args, work) != baseline:
                raise ValueError(("output mismatch", i, mode))
    print("Matched", len(cases), "cases on both paths against an independent image")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("image", type=Path)
    args = parser.parse_args()
    base, image = [path.resolve(strict=True) for path in (args.base, args.image)]
    if sha256(base.read_bytes()).digest() == sha256(image.read_bytes()).digest():
        parser.error("expected a distinct baseline")
    with TemporaryDirectory() as root:
        check(base, image, Path(root).resolve())
