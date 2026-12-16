#!/usr/bin/env python3
"""Benchmark the isolated GCC line search, a Rust port, and an algorithm change."""
import argparse
import ctypes as c
from functools import partial
import hashlib
from itertools import product
from pathlib import Path
import re
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "bench"))
from common import measure, save, run  # noqa: E402


def expected(s):
    h = 0
    for part in re.finditer(rb"\r\n|[\r\n]", s):
        h = (h * 65599 + part.end()) & ((1 << 64)-1)
    return h


def run_all(opts, tmp):
    text = (opts.source / "gcc/input.cc").read_text()
    a = text.index("static char *\nfind_end_of_line (char *")
    snippet = text[a:text.index("\n}", a)+2] + "\n"
    (tmp / "gcc-eol.inc").write_text(snippet)
    versions = {}
    funcs = {}
    for driver in ("g++-14", "clang++-19", "rustc"):
        versions[driver] = run(driver, "--version", read=True).splitlines()[0]
        target = tmp / (driver + ".so")
        if driver == "rustc":
            run(driver, "--edition=2021", "-Copt-level=3", "-Cpanic=abort", "--crate-type=cdylib",
                HERE / "scan.rs", "-o", target)
        else:
            run(driver, "-O3", "-std=c++17", "-fPIC", "-shared", "-I", tmp, HERE/"scan.cpp", "-o", target)
        lib = c.CDLL(str(target))
        fn = lib.scan
        fn.restype = c.c_uint64
        fn.argtypes = [c.c_char_p, c.c_size_t, c.c_size_t, c.c_int]
        funcs[driver] = fn
    checks = 0
    for length in range(7):
        for chars in product((b"a", b"\n", b"\r"), repeat=length):
            s = b"".join(chars)
            ref = expected(s)
            for cap in (1, 2, 3, 4, 8):
                for name, fn in funcs.items():
                    for variant in (0, 1):
                        if fn(s, length, cap, variant) != ref:
                            raise AssertionError((name, variant, s, cap))
                        checks += 1
    print("Short boundary checks", checks, flush=True)
    trials = []
    for name, data in (("gcc/cp/pt.cc", (opts.source / "gcc/cp/pt.cc").read_bytes()),
                       ("long line CRLF", b"x" * (2**20-1) + b"\r\nsecond\n")):
        ref = expected(data)
        count = 3
        def one(driver, mode):
            fn = funcs[driver]
            begin = time.perf_counter_ns()
            for _ in range(count):
                value = fn(data, len(data), 4096, mode)
            duration = time.perf_counter_ns()-begin
            if value != ref:
                raise AssertionError((driver, mode))
            return duration/1e6/count
        cases = {driver + (" resume" if mode else " original"): partial(one, driver, mode)
                 for mode in (0,1) for driver in funcs}
        row = measure(name, cases, opts.rounds)
        row.update(bytes=len(data), sha256_input=hashlib.sha256(data).hexdigest(),
                   hash64=hex(ref), per_sample=count)
        trials.append(row)
        save(opts.output, trials, drivers=versions, checks=checks,
             helper_sha256=hashlib.sha256(snippet.encode()).hexdigest())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--rounds", type=int, default=11)
    with tempfile.TemporaryDirectory() as directory:
        run_all(p.parse_args(), Path(directory))
