#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare lookup results in two cc1plus binaries on freestanding C++ inputs."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "exprstack"))
from compare import compile_one

STANDARDS = [dialect + year for dialect in ("c++", "gnu++")
             for year in ("98", "11", "14", "17", "20", "23", "26")]
CASES = {
    "anonymous": (True, """
        struct S {
          union { int x; float y; };
          int get() { return x; }
        };
        int read(S s) { return s.get(); }"""),
    "shadow": (True, """
        struct A { struct Tag {}; static const int Tag = 5;
                   int arr[A::Tag]; struct Tag member; };
        int length(A& a) { return sizeof(a.arr) / sizeof(int); }"""),
    "function": (True, """
        struct S { int f(int); int f(long); int g() {return f(7);} };
        int run(S& s) { return s.g(); }"""),
    "operators": (True, """
        struct S { operator int() const; operator long() const;
                   S& operator=(int); };
        long run(S s) { return (s = 7).operator long(); }"""),
    "nest": (True, """
        template<class T> struct A {
          typedef T value;
          template<class X> struct B { value f(X x) { return value(x); } };
        };
        int use(int x) { return A<int>::B<long>().f(x); }"""),
    "partial": (True, """
        template<class T> struct Box;
        template<class T> struct Box<T*> {
          typedef T value; Box& ref() { return *this; }
          value take(T x) {return x;}
        };
        int run(Box<int*>& a) {return a.ref().take(2);}"""),
    "bases": (True, """
        struct A { typedef int value; value f(long); };
        template<class T> struct B : T {
          using T::f; using typename T::value;
          value g() { return f(1L); }
        };
        int run(B<A>& b) { return b.g(); }"""),
    "overload_error": (False, "struct A { int f(int); long f(int); };"),
    "duplicate_error": (False, "struct A { union { int x; long y; }; int x; };"),
    "typedef_error": (False, "struct A { typedef int X; char X; };"),
    "lookup_error": (False, "struct A { int m() { return missing; } };"),
    "ambiguous": (False, """
        struct A { int index; }; struct B { float index; };
        struct D : A, B { int read() { return index; } };"""),
}


def run(base, candidate, work):
    (work / "tmp").mkdir()
    for name, (ok, source) in CASES.items():
        path = work / (name + ".cc")
        path.write_text(source + "\n")
        for standard in STANDARDS:
            opts = ["-quiet", "-nostdinc", "-O2", "-std=" + standard, "-frandom-seed=1"]
            expected = compile_one(base, path, opts, work, ok)[1]
            got = compile_one(candidate, path, opts, work, ok)[1]
            if expected != got:
                raise ValueError((name, standard, expected, got))
    print(f"Matched {len(CASES)} cases in {len(STANDARDS)} language modes")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        run(args.control.resolve(), args.candidate.resolve(), Path(directory).resolve())
