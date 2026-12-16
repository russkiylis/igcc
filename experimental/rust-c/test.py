#!/usr/bin/env python3
"""Run the same defined-in-C cases through GCC and igcc-rs. Requires native AArch64."""
import hashlib
from pathlib import Path
import platform
import random
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
RS = Path(sys.argv[1]).resolve(strict=True)
if platform.machine() != "aarch64":
    raise SystemExit("The runtime tests require native Linux AArch64")
rng = random.Random(20261216)


def expression(depth):
    if not depth or rng.random() < .19:
        return rng.choice(["a", "b", "c", "d", "0u", "1u", "0xffffffffu",
                           f"0x{rng.getrandbits(32):08x}u"])
    left = expression(depth - 1)
    op = rng.choice(["+", "-", "*", "^", "&", "|", "<<", ">>", "/", "%", "~", "neg"])
    if op == "~":
        return f"(~({left}))"
    if op == "neg":
        return f"(-({left}))"
    right = expression(depth - 1)
    if op in ["<<", ">>"]:
        right = f"({right} & 31u)"
    if op in ["/", "%"]:
        right = f"({right} | 1u)"
    return f"({left} {op} {right})"


def run(*args):
    return sp.run(args, check=True, text=True, capture_output=True).stdout


src = []
decl = []
checks = []


def add(types, expr):
    index = len(src)
    args = [("unsigned" if letter == "u" else "int", chr(97+i)) for i, letter in enumerate(types)]
    sig = ", ".join(f"{t} {a}" for t, a in args) or "void"
    name = f"case{index}"
    src.append(f"unsigned {name}({sig}) {{ return {expr}; }}")
    actual = ", ".join(f"({t})input[{k}]" for k, (t, _) in enumerate(args))
    for label in (name, "ref_" + name):
        decl.append(f"extern unsigned {label}({sig});")
    checks.append(f"    verify({index}, {name}({actual}), ref_{name}({actual}));")


for e in ["4294967295u", "0", "!0", "!!1", "(0 - 2u) + 7u", "0x80000000"]:
    add("", e)
for e in ["a", "0 - a", "0u + 11u", "a >> 31", "a << 17", "-a", "a * 17u + 3u", "!a",
          "a ^ (a >> 16)", "a | (a << 31)", "a - (a << 22)", "0u & (a >> 0)"]:
    add("u", e)
for e in ["a / 7", "a % 7", "a >> 5", "a >> (b & 31)", "a + 0xffffffffu", "a / (b | 2u)",
          "a ^ (b >> 11)", "1u + (a >> 1)"]:
    add("ii", e)
for op in ["<", "<=", ">", ">=", "==", "!="]:
    for types in ("ii", "ui", "iu", "uu"):
        add(types, f"a {op} b")
for e in ["a+b*c^d", "a-b-c+d", "a>>b%32u", "(a<<0) ^ b | c & d", "a % (b|1u)",
          "a/(c|1u) + d", "a+b<c-d", "a+b == c^d", "a/*gap*/ + +b", "!!a + b"]:
    add("uuuu", e)
add("uuuuuuuu", "(a+b)*(c-d) ^ (e + f) * (g - h)")
add("uuuuuuuu", "(a+b)*(c-d) + (e + f) * (g - h)")
for i in range(160):
    add("uuuu", expression(5))

harness = r"""
#include <stdio.h>
#include <stdlib.h>
static unsigned count;
static void verify(int i, unsigned candidate, unsigned reference) {
    if (candidate != reference) {
        fprintf(stderr, "case%d: got %u expected %u, check %u\n", i, candidate, reference, count);
        exit(1);
    }
    ++count;
}
static unsigned next(unsigned *x) {
    *x = *x * 1664525u + 1013904223u;
    return *x;
}
""" + "\n".join(decl) + r"""
int main(void) {
    const unsigned edge[] = {0, 1, 2, 31, 32, 0x7fffffff, 0x80000000, 0xffffffff, 0xfffffffe};
    unsigned state = 712367;
    for (unsigned i = 0; i < 1024; ++i) {
        unsigned input[8];
        for (unsigned k = 0; k < 8; ++k)
            input[k] = i < 81 ? edge[(k % 2 ? i / 9 : i % 9)] : next(&state);
""" + "\n".join(checks) + r"""
    }
    printf("Matched %u return values\n", count);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="test-igcc-rs-") as tmp:
    import os
    os.chdir(tmp)
    path = Path("kernels.c")
    path.write_text("\n".join(src) + "\n")
    print("Generated C functions:", len(src), "sha256", hashlib.sha256(path.read_bytes()).hexdigest())
    Path("client.c").write_text(harness)
    run(RS, "-c", path, "-o", "fast.o")
    run(RS, "-c", path, "-o", "second.o")
    if Path("fast.o").read_bytes() != Path("second.o").read_bytes():
        raise ValueError("non-deterministic object")
    run("gcc", "-std=c17", "-pedantic-errors", "-O2", "-c", path, "-o", "control.o")
    run("objcopy", "--prefix-symbols=ref_", "control.o", "ref.o")
    run("gcc", "-std=c17", "-O0", "client.c", "ref.o", "fast.o", "-o", "check")
    print(run("./check").strip())
    for linker in ("bfd", "mold"):
        run("gcc", "-fuse-ld=" + linker, "-shared", "fast.o", "-o", "library.so")
        data = run("readelf", "-Wl", "library.so")
        stack, = [s for s in data.splitlines() if "GNU_STACK" in s]
        if "RWE" in stack or " RW " not in stack:
            raise ValueError("unexpected stack permissions")
        print(linker, "shared object, RW stack")
    out = Path("kept.o")
    out.write_bytes(b"old")
    for invalid in ("#include <stdio.h>", "int f(int x){while(x){}return x;}",
                    "int f(int x){return x++;}", "void foo(void){}", "int m(int*p){return *p;}",
                    "int f(void){return 7;} int broken(", "int f(int a){return a!=;}",
                    "int f(int a){return ;}", "int f(int a){return a+3;}", ""):
        path.write_text(invalid)
        # The penultimate input is valid, but -O3 is intentionally unsupported.
        extra = ["-O3"] if invalid.endswith("a+3;}") else []
        result = sp.run([RS, *extra, "-c", path, "-o", out], capture_output=True)
        if result.returncode != 1 or out.read_bytes() != b"old":
            raise ValueError("unsupported input affected the output: " + invalid)
    print("10 negative tests, previous output preserved")
    run(RS, "-c", HERE / "example.c", "-o", "example.o")
    Path("cpp.cpp").write_text(
        'extern "C" int between(int,int,int);\n'
        'extern "C" unsigned mix(unsigned,unsigned);\n'
        'int main() {return between(-3,0,4)!=1 || between(9,2,7)!=0 || mix(1,0)!=(0x7feb352du^128u);}\n')
    run("g++", "-std=c++20", "cpp.cpp", "example.o", "-o", "cpp")
    run("./cpp")
    print("C++20 client passed")
