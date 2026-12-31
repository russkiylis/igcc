#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare both modes on explicit diagnostic and overload-resolution probes."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from run import SUITE

PREFIX = "void igcc_probe(int); void igcc_probe(double);\n"
CASES = {
    "plain": (True, "long f(int); short f(long); int g(){return f(42);}"),
    "typedef": (True, "using I=int; int f(I); int f(int x){return x;}"),
    "default": (True, "int f(int); int f(int=3); int f(double); int g(){return f();}"),
    "variadic": (True, "int f(...); int f(int); int g(){return f(42);}"),
    "old_friend": (True, """struct A { friend int f(A); };
      struct B { friend int f(B); }; int g(A a,B b){return f(a)+f(b);}"""),
    "dependent": (True, """template<class T> struct C {
        friend int f(C) requires (sizeof(T)>1) {return 2;}
        friend int f(C) requires (sizeof(T)==1) {return 1;}
      }; int g(){return f(C<int>()) + f(C<char>());}"""),
    "dependent_signature": (True, """template<class T> int call(typename T::value);
      template<class T> int call(T); struct A {using value=int;};
      int use(){return call<A>(1);}"""),
    "auto": (True, "auto f(int x){return x;} auto f(long x){return 2*x;} int g(){return f(5);}"),
    "virtual": (True, """struct B {virtual int f(int); virtual int f(double);};
      struct D:B {using B::f; int f(double) override;};
      int g(D& d){return d.f(4);}"""),
    "static": (True, "struct C{static int f(int); static int f(double);}; int g(){return C::f(2);}"),
    "pack": (True, """template<class... T> int f(int,T...);
      template<class... T> int f(double,T...); int g(){return f(2,1.0);}"""),
    "explicit_object": (True, """struct X {int f(this X&,int); int f(this X&,double);};
      int use(X& x) {return x.f(3);}"""),
    "conversion": (True, "struct C{operator int() const; operator long() const;}; int use(C c){return c;}"),
    "different_results": (False, "int f(int); double f(int);"),
    "alias_conflict": (False, "using A=long; char f(A); double f(long);"),
    "extern_c": (False, 'extern "C" int f(int); extern "C" int f(double);'),
    "virtual_return": (False, "struct A {virtual int f(int);}; struct B:A {double f(int) override;};"),
    "same_static": (False, "struct A {static int f(int); static double f(int);};"),
    "override": (False, "struct A{virtual int f(int);}; struct B:A{int f(float) override;};"),
    "ambiguous": (False, "int f(long); int f(double); int g(){return f(1);}"),
    "deleted": (False, "int f(int)=delete; int f(long); int g(){return f(1);}"),
    "same_prefix_alias": (False, "using I=long; int f(int,I); double f(int,long);"),
    "same_prefix_varargs": (True, """int f(int,...); int f(int,double);
      int g(){return f(42,1.0);}"""),
    "same_prefix_stream": (True, """struct S {};
      struct A {friend S& operator<<(S&,const A&);};
      struct B {friend S& operator<<(S&,const B&);};
      S& g(S& s,A a,B b){return s<<a<<b;}"""),
    "same_prefix_override": (False, """struct A {virtual int f(int,double);};
      struct B:A {short f(int,double) override;};"""),
    "recovery": (False, "int f(int); int f(,); int f(double); double f(int);"),
}
FLAGS = ((), ("-pedantic",), ("-pedantic-errors",), ("-fchecking=2",),
         ("--param=use-canonical-types=0",))


def compile_one(image, work, side, flags, valid):
    asm, deps = work / "check.s", work / "check.d"
    for file in (asm, deps):
        file.unlink(missing_ok=True)
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000", TMPDIR=str(work))
    env[SUITE.selector] = str(side)
    marker = SUITE.marker + str(side).encode() + b"\n"
    cmd = [image, "-quiet", "-nostdinc", "-O2", "-std=gnu++23", "-Wall", "-Wextra",
           "-frandom-seed=1", *flags, "-MD", deps, "-MT", "check.o", "check.cc", "-o", asm]
    p = subprocess.run(cmd, env=env, cwd=work, capture_output=True, timeout=30)
    if (p.returncode != int(not valid) or p.stdout or b"internal compiler error" in p.stderr
            or p.stderr.count(marker) != 1 or p.stderr.count(SUITE.marker) != 1
            or (not valid and b"error:" not in p.stderr)):
        raise ValueError((p.returncode, flags, p.stderr[:320]))
    if valid and (not asm.stat().st_size or not deps.stat().st_size):
        raise ValueError("empty output")
    return (p.returncode, p.stderr.replace(marker, b""),
            *(sha256(file.read_bytes()).digest() if file.is_file() else None for file in (asm, deps)))


def check(image, work):
    for name, (valid, text) in CASES.items():
        (work / "check.cc").write_text(PREFIX + text + "\n")
        for flags in FLAGS:
            a, b = (compile_one(image, work, side, flags, valid) for side in (0, 1))
            if a != b:
                raise ValueError(("different output", name, flags))
    print("Matched", len(CASES) * len(FLAGS), "diagnostic and resolution comparisons")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as root:
        check(args.image.resolve(), Path(root).resolve())
