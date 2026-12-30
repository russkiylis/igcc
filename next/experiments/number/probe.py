#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare two cc1plus images on focused examples and optional GNU source files."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

VALID = {
    "nested": """template<int> struct V { static constexpr int value=10; };
template<class> struct W {};
W<V<17>> x;
static_assert(V<4 >= 1>::value == 10);
static_assert(V<8 + (16 >> 2)>::value == 10);
int use(){return V<1 ? 3 : 4>::value;}""",
    "pack": """template<int...> struct N {static constexpr int n=1;};
template<int... I> int sum(){return N<1,0xff,077,1+I...>::n;}
int x=sum<2,3,4>();""",
    "lookup": """namespace Q { template<int I> struct Y { using type = int; }; }
struct V { template<int I> using F=Q::Y<I>; };
template<class T> auto get(typename T::template F<2>::type n) -> typename Q::Y<3>::type {return n;}
int x=get<V>(2);""",
    "literal": """constexpr unsigned long long operator "" _id(unsigned long long x) { return x+1; }
template<auto I> constexpr auto val=I;
static_assert(val<1_id> == 2 && val<0x8'0u> == 128);
int f(){return val<07>;}""",
    "fold": """template<int... I> struct P {};
template<int... I> void f(P<1, I...>) { static_assert(((I > 0) && ...)); }
void g(){ f(P<1,2,3>{}); }""",
    "dependent": """template<class T> struct A { template<int I> using B = T; };
template<class T> auto f(T x) { typename A<T>::template B<0> v(x); return v; }
int a=f(42);""",
    "rollback": """template<int> struct V { V(int) {} operator int()const{return 1;} };
int test(int x){ int y = (V<2>)x;
return (V<1>(y) + V<2>(x)) + sizeof(V<4>); }""",
    "macro": """#define ARG 3u
template<auto V> struct X{};
X<ARG> x;
X<1+ARG> y;""",
    "suffix_expression": """template<int I> struct V{};
template<class T> void test(T t){
 V<1 + sizeof(t)> a;
 V<2 + int{1}> b;
 (void)a; (void)b;
}
template void test(int);""",
}
CXX20 = {
    "float": """template<auto V> constexpr auto value=V;
static_assert(value<1.25> == 1.25 && value<0x1.8p+2> == 6);""",
    "constraint": """template<int I> concept Positive = I > 0;
template<class T> requires Positive<2 + sizeof(T)> auto f(T x) {return x;}
static_assert(requires { f(3); });""",
}
INVALID = {
    "suffix": "template<int> struct Z {}; Z<4_missing> z;",
    "incomplete": "template<int> struct Z {}; Z<3 + > z;",
    "negative_shift": "template<int> struct Z {}; Z<1 << -1> z;",
    "bad_pack": "template<int...> struct Z {}; Z<3 ...> z;",
    "misplaced_name": "template<class> struct Z {}; Z<1> z;",
    "bad_template": "template<template<int> class> struct Z {}; Z<1> z;",
    "unresolved": "template<int> struct Z {}; Z<1 + unknown > z;",
    "dependent_access": """class T { static constexpr int value=1; };
template<int> struct Z {}; Z<1 + T::value> z;""",
    "syntax": "template<int> struct Z {}; Z<1,> z;",
    "wrong_close": "template<int> struct Z {}; Z<1>> z;",
    "incomplete_operator": "template<int> void f(); void g(){ f<1 + >(); }",
    "not_a_number": "template<int> struct Z {}; Z<1.20e+> z;",
}
GNU = {"template":20, "cpp1z":17, "cpp2a":20, "cpp23":23, "cpp26":26,
       "parse":20, "lookup":20, "diagnostic":20, "concepts":20, "reflect":26, "ext":20}


def cases(source):
    yield "legacy", 14, "template<int> struct X {}; X<1> x;\n", True
    for dialect in (17, 20, 23, 26):
        for name, text in VALID.items():
            yield name, dialect, text, True
        if dialect >= 20:
            for name, text in CXX20.items():
                yield name, dialect, text, True
        for name, text in INVALID.items():
            yield name, dialect, text, False
    if source:
        for sub, dialect in GNU.items():
            for p in sorted((source/"gcc/testsuite/g++.dg"/sub).glob("*.C")):
                if p.stat().st_size >= 32768:
                    continue
                data = p.read_bytes()
                if re.search(rb"<\s*[0-9]", data) and not re.search(rb"#|dg-(additional-)?options|dg-ice", data):
                    yield sub+"/"+p.name, dialect, data, None


def compare(ref, other, source, temp):
    if sha256(ref.read_bytes()).digest() == sha256(other.read_bytes()).digest():
        raise ValueError("need two different cc1plus images")
    if source and not (source/"gcc/testsuite/g++.dg/template").is_dir():
        raise ValueError("expected GCC sources including g++.dg/template")
    result = Counter()
    evidence = sha256()
    with TemporaryDirectory(dir=temp) as tmp:
        root = Path(tmp)
        env = dict(PATH="/usr/bin:/bin", LC_ALL="C", TMPDIR=tmp, SOURCE_DATE_EPOCH="1750000000")
        for name, std, text, good in cases(source):
            path = root/"probe.cc"
            data = text.encode() if isinstance(text, str) else text
            path.write_bytes(data)
            def run(image):
                outfile = root/"result.s"
                outfile.unlink(missing_ok=True)
                child = subprocess.run([image,"-quiet","-nostdinc","-std=gnu++"+str(std),"-O2",
                                        "-fdiagnostics-color=never","-frandom-seed=number",
                                        "probe.cc","-o","result.s"], cwd=root, env=env,
                                       capture_output=True, timeout=30)
                if (child.returncode not in (0,1) or child.stdout or b"internal compiler error" in child.stderr
                        or good is not None and (not child.returncode) != good):
                    raise ValueError((name, std, child.returncode, child.stderr[:360]))
                return child.returncode,child.stderr,outfile.read_bytes() if not child.returncode else b""
            a = run(ref)
            if a != run(other):
                raise ValueError(("different result", name, std))
            result[("gnu_" if good is None else "local_")+("error" if a[0] else "success")] += 1
            evidence.update(f"{name} {std} {a[0]}".encode())
            for blob in (data,a[1],a[2]):
                evidence.update(sha256(blob).digest())
    if source and not result["gnu_success"] + result["gnu_error"]:
        raise ValueError("no suitable GNU tests found")
    return dict(counts=dict(result),cases=evidence.hexdigest())


if __name__ == "__main__":
    parser=ArgumentParser(description=__doc__)
    for name in ("control","trial","temp"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--source",type=Path)
    args=parser.parse_args()
    print(json.dumps(compare(args.control.resolve(),args.trial.resolve(),args.source,args.temp.resolve())))
