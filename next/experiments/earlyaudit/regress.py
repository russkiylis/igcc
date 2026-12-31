#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Focused class-scope fallback, ambiguity, diagnostics and parser recovery."""
from audit import options, measure, require

DIALECTS = tuple(d+y for d in ("c++","gnu++") for y in ("98","11","14","17","20","23","26"))

COMMON = {
    "flat/plain": """struct C { int a, b; int size() const { return a+b; } };
int probe(C x) { return x.size(); }""",
    "flat/adl": """struct Box { int n; friend int value(Box b) {return b.n;} };
int expose(Box b) {return value(b);}""",
    "flat/outer": """struct A { typedef long index;
struct B { typedef char index; index ch; }; index outer; };
typedef char check[(sizeof(A::B)==1 && sizeof(A::index)==sizeof(long))?1:-1];""",
    "ordinary/anonymous": """struct C { union { int number; float real; }; int tail; };
int probe(C& item) { return item.number+item.tail; }""",
    "ordinary/conversion": """struct Scalar { operator int() const {return 7;}
operator short() const {return 9;} }; int probe(Scalar x){return x.operator int();}""",
    "base/virtual": """struct Root { typedef int Tag; };
struct L:virtual Root {}; struct R:virtual Root {};
struct D:L,R { Tag field; int read(){return field;} }; int probe(D& d){return d.read();}""",
    "base/dependent": """struct P { typedef int T; static int f(long); };
template<class U> struct Child:U { using U::f; using typename U::T;
T read(T a){return f(a);} }; int probe(Child<P>& x){return x.read(1);}""",
    "recover/aggregate": """struct Primary { union {int a; long b;}; float a; };""",
    "recover/override": """struct P { virtual int op(int); };
struct Primary:P { virtual long op(int); };""",
    "recover/using": """struct P { typedef int T; };
struct Primary:P { using P::T; typedef long T; };""",
    "recover/qualifier": """struct Primary { int f() const; short f() const; };""",
    "recover/outside": """template<class T> struct Primary { typedef typename T::Missing member; };
Primary<int> force;""",
    "recover/incomplete": """struct Primary { struct Forward; Forward missing; int next; };""",
    "recover/template": """template<class Param> struct Primary { int Param; int next; };""",
    "recover/anonymous": """struct Primary { union { int v; }; union { long v; }; };""",
    "recover/comma": """struct Primary { int call(int,,long); int next; };""",
    "recover/bound": """struct Primary { int broken[1 + ]; int next; };""",
    "recover/semicolon": """struct Primary { int a int b; int next; };""",
    "recover/enumerator": """struct Primary { enum { broken = , fine = 2 }; int next; };""",
}
MODERN = {
    "ordinary/lambda": ("c++14", """struct R { int id;
int get(int arg) const { return [n=id,arg](){struct Local {int m;};
return Local{n+arg}.m;}(); } }; int probe(R obj){return obj.get(3);}"""),
    "ordinary/requires": ("c++20", """template<class T> struct Box {
int v; int read() requires(sizeof(T)==1) {return v;}
long read() requires(sizeof(T)>1) {return v;} };
int probe(Box<char>& b){ return b.read(); }"""),
    "ordinary/enum": ("c++20", """enum class Color {red,blue};
struct C {using enum Color; int test(){return red==Color::red;} };
int probe(C c){return c.test();}"""),
    "ordinary/explicit": ("c++23", """struct C {int n; int get(this C const& self){return self.n;} };
int probe(C c){return c.get();}"""),
    "ordinary/independent": ("c++26", """struct C { int _; int _; long n; };
long probe(C c){return c.n;}"""),
    "recover/independent": ("c++26", """struct Primary { int _; int _; int f(){return _;} };"""),
    "recover/enum": ("c++20", """enum class E {item}; struct Primary {using enum E; int item;};"""),
    "recover/constrained": ("c++20", """template<class T> struct Primary {
int read() requires(sizeof(T)>0); long read() requires(sizeof(T)>0); };"""),
}
TAIL = """
#line 710 "continued.cc"
struct After { int recovered; long recovered; };
struct Clean { int v; int get() {return v;} };
"""


def jobs():
    def make(name, code, dialect, *flags):
        text = code + (TAIL if name.startswith("recover/") else "\n")
        return (name+"-"+dialect, text.encode(), ("-std="+dialect,*flags))
    for name, code in COMMON.items():
        for dialect in DIALECTS:
            yield make(name,code,dialect)
    for name, (dialect, code) in MODERN.items():
        for mode in (dialect,dialect.replace("c++","gnu++")):
            yield make(name,code,mode)
    for flag,label in (("-fmodules","modules"),("-fchecking=2","checking"),
                       ("-pedantic-errors","strict")):
        for name in ("plain","outer","adl"):
            yield make(label+"/"+name, COMMON["flat/"+name], "c++20", flag)


def check(name, reference, counts):
    status, diagnostic, *_ = reference
    kind = name.split("/")[0]
    if kind == "recover":
        pos = diagnostic.find(b"continued.cc:710:")
        require(status==1 and pos>0 and b"error:" in diagnostic[:pos]
                and b"error:" in diagnostic[pos:],name+" did not recover")
    else:
        require(status==0,name+" should compile")
    if kind == "base":
        require(counts["bases"]>0,name+" did not reach base guard")
    if kind == "modules":
        require(counts["calls"]>0 and counts["attempts"]==0,name+" module guard")
    if kind == "flat":
        require(counts["hits"]>0,name+" did not prove a miss")


if __name__ == "__main__":
    measure(options().parse_args(),list(jobs()),check)
