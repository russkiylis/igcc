#!/usr/bin/env python3
"""Native arm64: small launcher choices, then a narrow C workload with executable checks."""
from argparse import ArgumentParser
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
import ctypes
import hashlib
import random
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bench"))
from common import measure, save, timed, run  # noqa: E402

HERE = Path(__file__).resolve().parent
FLAGS = {"IGCC_PIPE": "0", "IGCC_CACHE": "0", "IGCC_LD": "system", "CCACHE_DISABLE": "1"}


def launchers(work, rounds):
    run("gcc", "-O3", "-s", HERE / "exec.c", "-o", work / "c")
    run("gcc", "-nostdlib", "-static", "-s", ROOT / "bench/dispatch.S", "-o", work / "asm")
    for file in ("exec", "exec_min"):
        run("rustc", "--edition=2021", "-Copt-level=3", "-Cpanic=abort", "-Cstrip=symbols",
            HERE / (file + ".rs"), "-o", work / file)
    prefix = {"direct": [], "C": [work / "c"], "Rust std": [work / "exec"],
              "Rust no_std": [work / "exec_min"], "AArch64 asm": [work / "asm"]}
    for args in prefix.values():
        if run(*args, "/usr/bin/printenv", "PROBE", env={"PROBE": "a b"}, read=True) != "a b":
            raise RuntimeError("environment forwarding")
    units = {k: args[0].stat().st_size if args else 0 for k, args in prefix.items()}
    (work / "test.c").write_text("int square(int x){return x*x;}\n")
    for name, command, count in [
        ("exec true", ["/usr/bin/true"], 25),
        ("launch gcc -c", ["/usr/bin/gcc", "-O2", "-c", "test.c", "-o", "tool.o"], 2),
    ]:
        raw = {k: set() for k in prefix}
        def batch(label):
            total = 0
            for _ in range(count):
                obj = work / "tool.o"
                obj.unlink(missing_ok=True)
                total += timed(*prefix[label], *command, cwd=work)
                if name.startswith("launch"):
                    raw[label].add(hashlib.sha256(obj.read_bytes()).hexdigest())
            return total / count
        row = measure(name, {k: partial(batch, k) for k in prefix}, rounds)
        row.update(calls_per_sample=count, sizes=units)
        if name.startswith("launch"):
            if len(set.union(*raw.values())) != 1:
                raise ValueError("different GCC results")
            row["object_sha256"] = {k: list(v) for k, v in raw.items()}
        yield row


def kernels(n):
    return "".join("unsigned mix%d(unsigned x,unsigned k){return "
                   "((x^(x>>16))*0x%08xu+k)^(x<<7);}\n" %
                   (i, 0x7feb352d+2*i) for i in range(n))


def check(work, path, n, index):
    so = work / f"mix-{n}-{index}.so"
    run("gcc", "-shared", path, "-o", so)
    table = ctypes.CDLL(str(so))
    rng = random.Random(1729)
    mask = (1 << 32) - 1
    for i in range(n):
        f = getattr(table, f"mix{i}")
        f.argtypes = [ctypes.c_uint, ctypes.c_uint]
        f.restype = ctypes.c_uint
        for _ in range(32):
            x, k = rng.getrandbits(32), rng.getrandbits(32)
            expected = (((x ^ (x >> 16)) * (0x7feb352d + 2*i) + k) ^ (x << 7)) & mask
            if f(x, k) != expected:
                raise ValueError(f"wrong result in {path} function {i}")


def compile_c(work, binary, rounds):
    variants = {"GCC -O0": ["gcc", "-O0"], "GCC -O2": ["gcc", "-O2"],
                "igcc -O2": ["igcc", "-O2"], "Clang -O2": ["clang-19", "-O2"],
                "igcc-rs plain": [binary.with_name("igcc-rs-plain")], "igcc-rs": [binary]}
    for n in (1, 256):
        src = work / "mix.c"
        src.write_text(kernels(n))
        sizes = {}
        hashes = {}
        def one(label):
            path = work / "mix.o"
            path.unlink(missing_ok=True)
            t = timed(*variants[label], "-c", "mix.c", "-o", "mix.o", env=FLAGS, cwd=work)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if label not in sizes:
                raw = run("size", "-A", path, read=True)
                sizes[label] = sum(int(s.split()[1]) for s in raw.splitlines() if s.startswith(".text"))
                hashes[label] = digest
                check(work, path, n, len(sizes))
            elif hashes[label] != digest:
                raise ValueError(f"unstable {label} object")
            return t
        row = measure(f"{n} C functions", {k: partial(one, k) for k in variants}, rounds)
        row.update(text_bytes=sizes, distinct_object_hashes=hashes, checked_values_per_tool=n*32,
                   source_sha256=hashlib.sha256(src.read_bytes()).hexdigest())
        print("ELF .text bytes", sizes, flush=True)
        yield row


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("output")
    p.add_argument("--rounds", type=int, default=7)
    p.add_argument("--binary", type=Path, default=ROOT / "build/rust-c/igcc-rs")
    args = p.parse_args()
    rows = []
    with TemporaryDirectory() as directory:
        work = Path(directory)
        for group in (launchers(work, args.rounds), compile_c(work, args.binary.resolve(), args.rounds)):
            for item in group:
                rows.append(item)
                save(args.output, rows, rust=run("rustc", "--version", read=True),
                     clang=run("clang-19", "--version", read=True).splitlines()[0])
