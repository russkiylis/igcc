#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Alternate two cc1plus images on binary-expression probes and optional Qt input."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
from statistics import median
import subprocess
from time import monotonic_ns

QT = {"state": "commands/changestatecommand.cpp", "image": "container/imagecontainer.cpp",
      "instance": "container/instancecontainer.cpp"}
SYNTHETIC = ("atoms", "chains")
DIAGNOSTICS = {
    "precedence": (True, """int f(int a,int b,int c,int d,int e) {
        return a || b && c | d ^ e & a == b < c << d + e * a;
    }
    int g(bool b,int x) {return !b == x || (false && 1/0) || (true || 1/0);}
    int h(int x) { return 2 ^ 15 + x; }"""),
    "maxdepth": (True, """template<class T> auto f(T a,T b,T c,T d,T e,T y) {
        return a || b && c | d ^ e & a == b < c <=> d << e + a * b .* y;
    }"""),
    "fold": (True, """template<int... I> constexpr int sum() {return ((I+2*I) + ...);}
    static_assert(sum<2,3,4>() == 27);
    template<class... A> int mix(int x,A... a) { (x += ... += a); return x; }
    int f() { return mix(7,3,8,5); }"""),
    "shift": (True, """template<int I> struct A {static constexpr int x=I;};
    template<class T> struct B {static constexpr int x=T::x;};
    static_assert(B<A<8 + 4 * (8 >> 2)>>::x == 16);
    using T = decltype(1 + 2 * 3 - 4 / 2);
    int f(T x) {return x ? (x+=2*3) : throw x;}"""),
    "overload": (True, """struct S {int a;};
    S operator+(S,S); S operator*(S,S); S operator-(S,S);
    S f(S a,S b,S c) {return a+b*c-a*b+c*b-a;}"""),
    "operator": (False, "int f(int x) {return x + x * ;}"),
    "member": (False, "int f(int x) { return x << x + x * x .* x; }"),
    "eof": (False, "int f(int x) {return x || x && x | x ^ x & x == x < x << x + x *"),
    "template": (False, "template<int> struct A {}; A<1 + 2 * > a;"),
    "recover": (False, "int f() {return 1 + 2 * (3 + );} int g(int x) {return x + x*x;}"),
}


def synthetic(name):
    if name == "atoms":
        body = "".join("constexpr int a%d[]={" % i + ",".join(str((i+j) % 256) for j in range(256))
                       + "};\n" for i in range(1024))
        return body+"int f(){return a8[10] + a728[0];}\n"
    if name != "chains":
        raise ValueError(name)
    return ("template<class T> T f(T a,T b,T c,T d,T e) {\n"
            + "a = b || c && d | e ^ b & c == d < e << a + b * c - d / e;\n"*16000
            + "return a;}\nint g() {return 0;}\n")


def options(sysroot, source, private=None):
    opts = ["-quiet", "-nostdinc", "-D_GNU_SOURCE", "-std=gnu++20", "-O2", "-g0", "-fPIC",
            "-frandom-seed=exprstack", "-Wno-attributes", "-fdiagnostics-color=never"]
    if source is None:
        return opts
    triple = "x86_64-linux-gnu"
    base = sysroot/"usr/include"
    gcc = sysroot/"usr/lib/igcc/toolchains/16/lib/gcc"/triple/"16/include"
    std, qt = gcc/"c++", base/triple/"qt6"
    extra = (private/"usr/include"/triple/"qt6" if private else qt)/"QtCore/6.8.2"
    inc = [std, std/triple, std/"backward", gcc, base/triple, base, qt, qt/"QtCore", qt/"QtGui",
           extra, extra/"QtCore"]
    if not all(p.is_dir() for p in inc):
        raise ValueError("need the complete x86-64 Linux C++, Qt and QtCore private headers")
    return opts + ["-DQT_GUI_LIB", "-DQT_CORE_LIB", *("-isystem"+str(p) for p in inc),
                   *("-I"+str(source/p) for p in ("commands", "container", "types", "interfaces"))]


def cpu():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((r.ru_utime+r.ru_stime)*1e9)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def compile_one(image, path, opts, work, good):
    asm, dep = work/"probe.s", work/"probe.d"
    for p in asm, dep:
        p.unlink(missing_ok=True)
    command = [image, *opts, "-MD", dep, "-MT", "probe.o", path, "-o", asm]
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000", TMPDIR=str(work/"tmp"))
    start_cpu, begin = cpu(), monotonic_ns()
    p = subprocess.run(command, cwd=work, env=env, capture_output=True, timeout=180)
    timing = [monotonic_ns() - begin, cpu() - start_cpu]
    if (p.returncode != int(not good) or p.stdout or b"internal compiler error" in p.stderr
            or (not good and b"error:" not in p.stderr)):
        raise ValueError((p.returncode, path.name, p.stderr[:400]))
    if good and (asm.stat().st_size == 0 or dep.stat().st_size == 0):
        raise ValueError("missing output")
    return timing, [p.returncode, sha256(p.stderr).hexdigest(),
                    *(digest(q) if q.exists() else None for q in (asm,dep))]


def summary(rows):
    result = {}
    for j, name in enumerate(("wall", "cpu")):
        ratios = [r["stack"][j]/r["base"][j] for r in rows]
        result[name] = dict(median_ratio=median(ratios), wins=sum(r < 1 for r in ratios), pairs=len(rows))
    return result


def main():
    cli = ArgumentParser(description=__doc__)
    for key in ("control", "trial", "work"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--sysroot", type=Path, default=Path("/"))
    cli.add_argument("--private", type=Path, help="root of the extracted Qt private headers")
    cli.add_argument("--source", type=Path, help="Qt Creator qmlcomm directory")
    cli.add_argument("--rounds", type=int, default=12)
    cli.add_argument("--reverse", action="store_true")
    cli.add_argument("--cases", nargs="+", choices=(*SYNTHETIC,*QT))
    args = cli.parse_args()
    cases = args.cases or list(SYNTHETIC) + (list(QT) if args.source else [])
    if args.rounds not in range(2, 65, 2) or len(set(cases)) != len(cases):
        cli.error("need even 2..64 rounds and unique case names")
    work = args.work.resolve()
    source = args.source.resolve() if args.source else None
    if (source is None and any(k in QT for k in cases)) or (source and work.is_relative_to(source)):
        cli.error("Qt cases require a source directory separate from work")
    images = dict(base=args.control.resolve(strict=True), stack=args.trial.resolve(strict=True))
    data = dict(images={k:digest(v) for k,v in images.items()}, diagnostics={}, cases={})
    if len(set(data["images"].values())) != 2:
        cli.error("need distinct compiler images")
    opts = options(args.sysroot.resolve(), source, args.private.resolve() if args.private else None)
    work.mkdir(mode=0o700)
    (work/"tmp").mkdir(mode=0o700)
    for name,(good,text) in DIAGNOSTICS.items():
        path = work/(name+".cc")
        path.write_text(text+"\n")
        prods = [compile_one(image,path,opts+["-Wall","-Wextra"],work,good)[1] for image in images.values()]
        if prods[0] != prods[1]:
            raise ValueError(("different diagnostics or output",name))
        data["diagnostics"][name] = dict(input=digest(path), products=prods[0])
    for name in cases[::-1] if args.reverse else cases:
        if name in QT:
            path = source/QT[name]
        else:
            path = work/(name+".cc")
            path.write_text(synthetic(name))
        before, rows, expected = digest(path), [], None
        for i in range(-1,args.rounds):
            row = {}
            for side in list(images)[::1 if i % 2 == 0 else -1]:
                timing, product = compile_one(images[side],path,opts,work,True)
                if expected is None:
                    expected = product
                if product != expected:
                    raise ValueError(("different assembly, dependencies or diagnostics",name,side,i))
                row[side] = timing
            if i >= 0:
                rows.append(row)
        if digest(path) != before:
            raise ValueError(("input changed",name))
        data["cases"][name] = dict(input=before, products=expected, rows=rows)
        print(name, summary(rows), flush=True)
    if data["images"] != {k:digest(v) for k,v in images.items()}:
        raise ValueError("compiler changed")
    with (work/"report.json").open("x") as f:
        json.dump(data, f, indent=2)


if __name__ == "__main__":
    main()
