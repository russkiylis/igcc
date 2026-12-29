#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from argparse import ArgumentParser
from pathlib import Path
from time_seen import SPEC
from gxx_cases import run

EXTRA={
    "igcc/special.C":b"""
struct S { int n; constexpr int read() const {return n;} };
using Member = int (S::*)() const;
int f(S s, Member m=&S::read) {return (s.*m)();}
using Vec = int __attribute__((vector_size(16)));
Vec g(Vec x) {return x + Vec{1,2,3,4};}
__complex__ double h() {return 2.0 + 3.0i;}
""",
    "igcc/private.C":b"""
int f(int x) {
  static const int c = 10;
  const int &r = c;
  int sum = 0;
  #pragma omp parallel for firstprivate(r) reduction(+:sum)
  for(int i=0; i<x; ++i) sum += i+r;
  return sum;
}
""",
    "igcc/promotion.C":b"""
consteval int add(int a) { return a+1; }
template<class T> constexpr int apply(T t) { return add(t); }
static_assert(apply(4)==5);
int error(int n) {return apply(n);}
""",
    "igcc/address.C":b"""
consteval int twice(int a) {return a*2; }
auto escape = &twice;
""",
    "igcc/if.C":b"""
consteval int triple(int a) {return 3*a;}
constexpr int use(int a) {
   if consteval {return triple(a);}
   else {return a+3;}
}
static_assert(use(3)==9);
int g(int x) {return use(x);}
""",
    "igcc/lifetime.C":b"""
struct V { int value; V(int a):value(a){} ~V(); };
int consume(const V& a);
int f(int n) {return consume(n?V(n):V(42));}
""",
    "igcc/nonodr.C":b"""
template<unsigned N> struct R { static const int n=N; };
constexpr int f(bool b) {return b ? R<7>::n : R<12>::n;}
int g(bool b) {return f(b);}
""",
    "igcc/save.C":b"""
struct S { int n; };
int f(S *s, int n) {
  typedef int row[n+1];
  row local;
  local[n] = s->n;
  return (s++->n ?: local[n]) + sizeof(local);
}
""",
}

if __name__=="__main__":
    cli=ArgumentParser(description="Compile GNU and focused C++ cases in six modes")
    cli.add_argument("archive",type=Path)
    cli.add_argument("tool",type=Path)
    cli.add_argument("out",type=Path)
    opt=cli.parse_args()
    run(opt.archive,opt.tool.resolve(),SPEC,opt.out,EXTRA)
