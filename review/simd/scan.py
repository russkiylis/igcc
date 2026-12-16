#!/usr/bin/env python3
"""Compile an isolated scanner in the same source tree as an igcc AMD64 build."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
LEX = "59a97e1755b73314b2fd987e80f563eab0c341eb24b960f82ddde20dc146acf0"
NAMES = ("pt", "plot", "lex", "long")
TRIALS = 12
BOUNDARIES = 33 * 161 * 5 * (2 + 5 * 4)


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def run(*words):
    return sp.check_output(words, text=True).strip()


def verify(data):
    require(data["source"] == LEX and data["guard"] == BOUNDARIES, "input or boundary count")
    fallback = ("sse2", "legacy") if data.get("allow_legacy", False) else ("sse2",)
    require(data["scanner"] in (("avx2",) if data["avx2"] else fallback), "unexpected dispatch")
    require(data["patch"] == digest(HERE/"dispatch.patch") and data["code"] == digest(HERE/"scan.cc"),
            "mismatched implementation")
    require(list(data["cases"]) == list(NAMES), "case membership")
    print(data["scanner"], "tested", data["guard"], "boundaries")
    for name, row in data["cases"].items():
        require(row["bytes"] > 0 and row["reps"] > 0 and len(row["samples"]) == 3 * TRIALS, "sample count")
        elapsed = [[], [], []]
        for n, (idx, ns) in enumerate(row["samples"]):
            i, j = divmod(n, 3)
            require(idx == (((2-j) if i % 2 else j) + i//2) % 3 and ns > 0, "order or time")
            elapsed[idx].append(ns)
        speeds = [row["bytes"]*row["reps"]/median(a) for a in elapsed]
        print(name, "word, SSE2, auto (GB/s)", *(f"{s:.2f}" for s in speeds),
              "auto/word", round(speeds[2]/speeds[0], 3),
              "auto/SSE2", round(speeds[2]/speeds[1], 3),
              "wins", sum(b < a for a, b in zip(elapsed[1], elapsed[2])))


def bench(binary, inputs, allow_legacy=False):
    status, guard = run(binary).splitlines()
    _, method, _, avx = status.split()
    require(guard == f"guard {BOUNDARIES}" and avx in ("0", "1"), "guard page")
    data = dict(scanner=method, avx2=bool(int(avx)), guard=BOUNDARIES, cases={}, source=LEX,
                patch=digest(HERE/"dispatch.patch"), code=digest(HERE/"scan.cc"), scan=digest(binary))
    if allow_legacy:
        data["allow_legacy"] = True
    for name, path in zip(NAMES, inputs, strict=True):
        size = path.stat().st_size
        repetitions = max(1, 12 * 1024**2 // size)
        lines = run(binary, path, str(repetitions)).splitlines()
        require(lines[0] == status, "inconsistent dispatch")
        samples = []
        for line in lines[1:]:
            i, idx, kind, ns, check = line.split()
            require(int(i) == len(samples)//3, "round")
            require(kind == ("word", "sse2", method)[int(idx)], "selected scanner")
            if not samples:
                total = check
            require(check == total, "scanner mismatch")
            samples.append([int(idx), int(ns)])
        data["cases"][name] = dict(sha256=digest(path), bytes=size, reps=repetitions, samples=samples,
                                   checksum=total)
    verify(data)
    return data


def build(work, temp, out, source="scan", patch="dispatch.patch"):
    src = work / "src"
    inc = src / "libcpp"
    lex = inc / "lex.cc"
    require(digest(lex) == LEX, "wrong lex.cc")
    patched = temp / "libcpp"
    patched.mkdir()
    (patched / "lex.cc").write_bytes(lex.read_bytes())
    sp.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", HERE / patch], cwd=temp, check=True)
    flags = ["-O3", "-std=gnu++17", "-march=x86-64", "-mtune=generic", "-fno-exceptions",
             "-fno-rtti", "-ffunction-sections", "-fdata-sections", "-Wl,--gc-sections",
             "-I"+str(patched), "-I"+str(work/"build/libcpp"), "-I"+str(inc),
             "-I"+str(src/"include"), "-I"+str(inc/"include"), HERE/(source+".cc")]
    for cc, output in (("clang++-19", out/source), ("g++-14", temp/(source+"-gcc"))):
        sp.run([cc, *flags, "-o", output], cwd=temp, check=True)
        print(cc, run(output))
        # GCC 14 enables its own AT&T-only pcmpestri code in lex.cc. Clang
        # excludes it. Test both dialects on this integrated Clang build.
        if source == "shuffle" and cc.startswith("clang"):
            other = temp/(cc+"-intel")
            sp.run([cc, *flags, "-masm=intel", "-o", other], cwd=temp, check=True)
            require(run(other) == run(output), "assembly dialect")
    return out / source


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--work", type=Path)
    p.add_argument("--binary", type=Path)
    p.add_argument("--plot", type=Path)
    p.add_argument("--allow-legacy", action="store_true",
                   help="accept a binary built by G++ with its original SSE2/4.2 fallback")
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    if args.check:
        return verify(json.loads(args.out.read_text()))
    work = args.work.resolve(strict=True)
    directory = args.out.resolve().parent
    with tempfile.TemporaryDirectory(dir=directory) as td:
        tmp = Path(td)
        binary = args.binary.resolve(strict=True) if args.binary else build(work, tmp, directory)
        long_file = tmp / "long.c"
        long_file.write_bytes((b"a" * 4095 + b"\n") * 256)
        result = bench(binary, [work/"src/gcc/cp/pt.cc", args.plot, work/"src/libcpp/lex.cc", long_file],
                       args.allow_legacy)
        args.out.write_text(json.dumps(result, indent=2)+"\n")


if __name__ == "__main__":
    main()
