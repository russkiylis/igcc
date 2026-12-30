#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare diagnostics, GIMPLE dumps and assembly across nine C++ cases."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import subprocess
from tempfile import TemporaryDirectory

inputs={
'vla':"""int f(int n,int &j) { int a[n+j++]; a[n]=j; return a[n]+sizeof(a); }""",
'gnu':"""int f(int& i) { return ({ int j=i++; ({ int x=j; x ?: ++i; }); }) + ({int x=i; x++;}); }""",
'eh':"""struct S {S(int); ~S(); int i;};
int f(int x) {try {S s(x); return (x ? S(x+1) : S(x++ )).i + s.i; } catch (...) {throw;} }""",
'bound':"""struct S {int v[2];}; int f(int x) {return S{{x++,++x}}.v[1];}""",
'pointer':"""struct S { long v; int f(int) const; }; template<class T> auto p(T &x) { return &x; }
int f(S s,long S::*m,int (S::*q)(int) const) {return (p(s)->*q)(s.*m);}""",
'constant':"""struct X {int a;}; template<int I> int f() { constexpr X a[]{ {I},{I+1} }; return a[I&1].a; }
int g() {return f<7>();}""",
'omp':"""void f(int *p,int n) {int s=0;
#pragma omp parallel for reduction(+:s)
for(int i=0;i<n;i++) s+=p[i]; p[0]=s;}""",
'volatile':"""volatile int &f(int *p) { volatile int& r= *p; r+=2; return r;}""",
'loc':"""const char *s() { return "hi"; } const int &f() { return 2; }""",
}


def run(images, work):
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", TMPDIR=str(work), SOURCE_DATE_EPOCH="1750000000")
    out = {}
    for level in ("-O0", "-O2"):
        for name, source in inputs.items():
            (work/"bound.cc").write_text(source+"\n")
            got = []
            for exe in images:
                files = [work/"bound.gimple", work/"bound.s"]
                for path in files:
                    path.unlink(missing_ok=True)
                args = [exe, "-std=gnu++20", level, "-g", "-quiet", "-nostdinc", "-fchecking=2", "-Wall",
                        "-fdump-tree-gimple=bound.gimple", "-frandom-seed=bound", "-fdiagnostics-color=never",
                        "bound.cc", "-o", "bound.s"]
                if name == "omp":
                    args.insert(1, "-fopenmp")
                r = subprocess.run(args, cwd=work, env=env, capture_output=True, timeout=20)
                if r.returncode or r.stdout or any(not path.stat().st_size for path in files):
                    raise ValueError((name, level, r.returncode, r.stderr[:600]))
                got.append([sha256(b).hexdigest() for b in (r.stderr, *(p.read_bytes() for p in files))])
            if got[0] != got[1]:
                raise ValueError((level, name, got))
            out[name+level] = got[0]
    return out


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    for key in ("control", "trial", "report"):
        cli.add_argument(key, type=Path)
    args = cli.parse_args()
    images = [p.resolve(strict=True) for p in (args.control, args.trial)]
    ids = [sha256(p.read_bytes()).hexdigest() for p in images]
    if len(set(ids)) != 2 or args.report.exists():
        cli.error("need two different compilers and a fresh report")
    with TemporaryDirectory(dir=args.report.resolve().parent) as d:
        cases = run(images, Path(d))
    with args.report.open("x") as f:
        json.dump(dict(images=ids, cases=cases), f, indent=2)
    print(len(cases), "matching diagnostics, GIMPLE and assembly")
