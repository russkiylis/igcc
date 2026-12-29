#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stress spill slots, recursion, mostly constant expressions and cleanup in cp_fold."""
from argparse import ArgumentParser
from pathlib import Path
import sys

from time_foldmap import SPEC, HERE
from gxx_cases import run
sys.path.insert(0,str(HERE.parent/"seen"))
from gxx_seen import EXTRA

TYPES={
    "igcc/spill.C":b"unsigned f(unsigned x) {\n"+b"".join(
        f"x = (x ^ {i}u) + ((x << {i%11}) | (x >> {i%7}));\n".encode()
        for i in range(1200))+b"return x; }\n",
    "igcc/many.C":b"".join(
        f"unsigned m{i}(unsigned x) {{ return ({i}u+x) ^ (x<{i%8}u ? x*x : x+3u); }}\n".encode()
        for i in range(140)),
    "igcc/trees.C":b"""
template<int I> struct Chain {
  static constexpr unsigned f(unsigned x) {
    if consteval { return Chain<I-1>::f(x+I); }
    else { return Chain<I-1>::f(x+I) ^ I; }
  }
};
template<> struct Chain<0> { static constexpr unsigned f(unsigned x) { return x; } };
static_assert(Chain<42>::f(0)==903);
unsigned f(unsigned x) { return Chain<42>::f(x); }
""",
    "igcc/cleanups.C":b"""
struct D {
    int *p;
    constexpr ~D() { ++*p; }
    constexpr D(int &x) : p(&x) { x+=2; }
};
constexpr int f(int i) {
    for (int j=0; j<4; ++j) { D d{i}; if (j==1) continue; if(i>100) break; }
    return i;
}
static_assert(f(4)==16);
int test(int x) { return f(x); }
""",
    "igcc/aliases.C":b"""
int f(int &x, int (&a)[8]) {
    auto next = [&]() -> int & { return a[(x++) & 7]; };
    int b = next() ?: next();
    return b + (x > 0 ? next() : 0);
}
""",
    "igcc/staged.C":b"""
consteval int twice(int x) { return x * 2; }
template<class T> constexpr int twice_v(T x) {
    if consteval { return twice(x); } else { return x+x; }
}
struct Base { int n; };
struct Derived:Base { consteval Derived(int x): Base{twice(x)} {} };
static_assert(Derived(3).n == twice_v(3));
int f(int x) { return twice_v(x)+Derived(8).n; }
""",
    "igcc/escape.C":b"""
consteval int a(int n) { return n+1; }
constexpr auto fn = &a;
""",
    "igcc/overflow.C":b"""
constexpr int f(int n) { return n+1; }
constexpr int a=f(__INT_MAX__);
""",
    "igcc/end.C":b"""
struct D { int *a; constexpr ~D() {++*a;} };
constexpr int f() { int *x=new int(2); D d{x}; delete x; return 1; }
static_assert(f()==1);
""",
    "igcc/dangle.C":b"""
consteval int f() { int *p=new int(2); return *p; }
int x=f();
""",
}
INVALID={"igcc/escape.C","igcc/overflow.C","igcc/dangle.C","igcc/end.C"}

if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("tool",type=Path)
    cli.add_argument("out",type=Path)
    opt=cli.parse_args()
    run(opt.archive,opt.tool.resolve(),SPEC,opt.out,{**EXTRA,**TYPES})
