#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the GCC field scan on partially built, unusual and invalid records."""
from argparse import ArgumentParser
from pathlib import Path
import sys

from time_fields import SPEC, HERE
from gxx_cases import run
sys.path.insert(0,str(HERE.parent/"seen"))
from gxx_seen import EXTRA

TYPES={
    "igcc/flex.C":b"""
struct Flex { unsigned n; int data[]; };
template<class T> auto get(T *p) { return p->data[p->n-1]; }
int f(Flex &obj) { return get(&obj); }
""",
    "igcc/narrow.C":b"""
struct __attribute__((packed)) Bits {
  unsigned :0; unsigned x:3; union { int a; unsigned b; }; unsigned y:7;
};
template<class T> int get(T *p) { return p->x + p->a + p->y; }
int f(Bits &obj) { return get(&obj); }
""",
    "igcc/variant.C":b"""
struct A { int n; virtual int f() const; };
struct B : virtual A { [[no_unique_address]] struct E {} e; };
struct C : virtual A { int i; };
struct D : B, C { int f() const override { return n+i; } };
template<class T> int call(T &t) { return t.f(); }
int f(D &d, const D &other) { return call(d) + call(other); }
""",
    "igcc/cycle.C":b"""
template<class T> struct Node { T val; Node *prev,*next; };
struct List { Node<List> *head; };
template<class T> bool cycle(T &l) { return l.head->val.head==l.head; }
bool f(List &l) { return cycle(l); }
""",
    "igcc/group.C":b"""
template<unsigned N> struct S { char storage[N]; };
struct __attribute__((aligned(64))) A { S<0> zero; S<12> body; };
template<class T> int f(T &t) { return sizeof(t); }
int g(A &a) { return f(a)+f(a.body); }
""",
    "igcc/completion.C":b"""
struct T;
template<class U> struct Ref { U *value; };
Ref<T> first;
struct T { int i; Ref<T> other; void member(); };
template<class V> int read(V &x) { return x.other.value->i; }
int f() { return read(*first.value); }
""",
    "igcc/local.C":b"""
int f(int n) {
  struct Local { unsigned n; int *p; };
  int data[n];
  Local o{unsigned(n),data};
  auto l = [&o,&data] { return sizeof(data) + o.n; };
  return l();
}
""",
    "igcc/vla_member.C":b"""
int f(int n) { struct Bad { int storage[n]; }; return sizeof(Bad); }
""",
    "igcc/vla_type.C":b"""
template<class T> int call(T &) { return sizeof(T); }
int f(int n) { typedef int row[n]; row data; return call(data); }
""",
    "igcc/recursive.C":b"""
struct Recursive { int first; Recursive r; };
Recursive value;
""",
}
INVALID={"igcc/vla_member.C","igcc/vla_type.C","igcc/recursive.C"}

if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("tool",type=Path)
    cli.add_argument("out",type=Path)
    opt=cli.parse_args()
    run(opt.archive,opt.tool.resolve(),SPEC,opt.out,{**EXTRA,**TYPES})
