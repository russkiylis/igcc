#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check direct type substitution and dependent fallback cases."""
from argparse import ArgumentParser
from pathlib import Path
import sys

from time_subst import SPEC, HERE
from gxx_cases import run
sys.path.insert(0,str(HERE.parent/"seen"))
from gxx_seen import EXTRA

TYPES={
    "igcc/qualifiers.C":b"""
template<class A,class B> constexpr bool same=__is_same(A,B);
template<class T> struct F { using type=T; using cv=volatile const T; };
using fn=int(int);
using a=int[3];
static_assert(same<F<a>::cv,const volatile int[3]>);
static_assert(same<F<int&>::cv,int&>);
static_assert(same<F<fn>::type,fn>);
static_assert(same<F<const int>::type,const int>);
int f(F<int>::type n) { return n; }
""",
    "igcc/outer.C":b"""
template<class T> struct A {
  using at=T;
  template<class U> struct B {
    template<class V> static int f(const T& a, U b, V c) {return a+b+c;}
    using first=at;
    using second=U;
  };
};
using K=A<int>::B<unsigned>;
static_assert(__is_same(K::first,int) && __is_same(K::second,unsigned));
int f(int a) { return K::f(a,2,3L); }
""",
    "igcc/subpack.C":b"""
template<class... T> struct P {
  template<T... v> struct Q {static constexpr int sum=(v+...+0);};
  template<class... U> static int add(U... v) {return (T(v)+...+0);}
};
static_assert(P<int,char,long>::Q<1,2,3>::sum==6);
static_assert(P<>::Q<>::sum==0);
int f() { return P<char,int>::add(1,2); }
""",
    "igcc/deduced.C":b"""
template<class T> struct Box {
  T x;
  template<class U> struct Inner { T a; U b; };
};
template<class A> Box(A) -> Box<A>;
constexpr auto a=Box{4u};
static_assert(__is_same(decltype(a.x),unsigned));
auto inner=Box<int>::Inner<long>{1,2};
""",
    "igcc/cvref.C":b"""
template<class T> using ref=T&&;
template<class T> ref<T> f(T&& t) noexcept {return static_cast<T&&>(t);}
int a;
static_assert(__is_same(decltype(f(a)),int&));
static_assert(__is_same(decltype(f(0)),int&&));
const auto b=f(a);
""",
    "igcc/need_alias.C":b"""
struct Yes { using type=unsigned; };
template<class T> requires requires {typename T::type;}
auto t(T) -> typename T::type {return 1;}
long t(...) {return 2;}
static_assert(__is_same(decltype(t(Yes{})),unsigned));
static_assert(__is_same(decltype(t(3)),long));
int use(){ return t(Yes{})+t(3); }
""",
    "igcc/missing_type.C":b"""
template<class T> struct Wrap { using x=typename T::type; };
Wrap<int>::x value;
""",
    "igcc/not_a_type.C":b"""
template<class T,class U> struct Wrap { using x=typename T::template Q<U>; };
struct Bad { template<class U> static int Q(U); };
Wrap<Bad,double>::x value;
""",
    "igcc/array_ref.C":b"""
template<class T> struct X { using a=T[2]; };
X<int&>::a invalid;
""",
    "igcc/wrong_arity.C":b"""
template<class T> struct A {template<class U, class V> struct X {};};
A<int>::X<char> invalid;
""",
}
INVALID={"igcc/missing_type.C","igcc/not_a_type.C","igcc/array_ref.C","igcc/wrong_arity.C"}

if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("tool",type=Path)
    cli.add_argument("out",type=Path)
    opt=cli.parse_args()
    run(opt.archive,opt.tool.resolve(),SPEC,opt.out,{**EXTRA,**TYPES})
