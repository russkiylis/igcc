#!/usr/bin/env python3
"""Compare native GCC 14 and igcc dumps and OpenMP tables without editing the tests."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess as sp
from tempfile import TemporaryDirectory

SVE = "gcc.dg/vect/vect-fncall-mask.c"
IFCVT = "gcc.dg/vect/vect-ifcvt-19.c"
GOMP = "g++.dg/gomp/declare-target-3.C"
BINDIR = Path(os.getenv("IGCC_BINDIR", "/usr/bin")).resolve()
ENV = dict(PATH="/usr/bin:/bin", LC_ALL="C", IGCC_CACHE="0")
TARGETS = {
    "arm64": ("aarch64-linux-gnu", SVE, "-march=armv8.2-a+sve", b".xword"),
    "amd64": ("x86_64-linux-gnu", IFCVT, "-fgimple", b".quad"),
}


def require(ok, name):
    if not ok:
        raise ValueError(name)


def compilers(tool):
    return Path("/usr/bin") / (tool + "-14"), BINDIR / ("i" + tool)


def target():
    arch = sp.check_output(["dpkg", "--print-architecture"], env=ENV, text=True).strip()
    require(arch in TARGETS, f"Expected Debian amd64 or arm64, got {arch}")
    triplet, source, flag, word = TARGETS[arch]
    for tool in ("gcc", "g++"):
        for driver in compilers(tool):
            actual = sp.check_output([driver, "-dumpmachine"], env=ENV, text=True).strip()
            require(actual == triplet, f"{driver}: expected {triplet}, got {actual}")
    print("Native target", arch, triplet)
    return source, flag, word


def check_table(left, right, word):
    def table(data):
        require(b"\n.offload_var_table:\n" in data, "Missing OpenMP variable table")
        return data.split(b"\n.offload_var_table:\n", 1)[1].split(b".section", 1)[0]
    actual = table(left)
    require(actual == table(right), "Offload tables differ")
    variables = re.findall(rb"(?m)^[ \t]*" + re.escape(word) + rb"[ \t]+([a-z])[ \t]*$", actual)
    require(sorted(variables) == [bytes([i]) for i in b"bcdefg"], "Unexpected offload table")
    print("Identical .offload_var_table with " + word.decode() + ":", b" ".join(variables).decode())


def reproduce(root, name, flags, fixed, word):
    src = root / name
    assembly = src.stem + ".s"
    args = [src.name, "-fdiagnostics-plain-output", *flags]
    if fixed:
        args.append("-frandom-seed=igcc")
    args.extend(["-S", "-o", assembly])
    tool, suffix = ("g++", ".gimple") if name == GOMP else ("gcc", ".ifcvt")
    reference, candidate = compilers(tool)
    print(reference, "and", candidate, *args)
    builds = []
    with TemporaryDirectory(prefix="igcc-dump-", dir=os.getenv("TMPDIR") or None) as tmp:
        work = Path(tmp) / "build"
        work.mkdir()
        for compiler in (reference, candidate):
            # Same filenames, same paths, no reuse of results from the first command.
            (work / src.name).write_bytes(src.read_bytes())
            sp.run([compiler, *args], cwd=work, env=ENV | dict(HOME=tmp, TMPDIR=tmp), check=True)
            dump, = work.glob("*" + suffix)
            asm = work / assembly
            builds.append((dump.read_bytes(), asm.read_bytes()))
            for output in work.iterdir():
                if output.name != src.name:
                    output.unlink()
    (tree, left), (other_tree, right) = builds
    require(tree == other_tree, "Intermediate output differs")
    print(suffix, "identical", sha256(tree).hexdigest())
    if name == SVE:
        gt = re.search(rb"gimple_assign <gt_expr, (_\d+), _1, 1\.01e\+2, NULL>", tree)
        require(gt and b"gimple_assign <bit_not_expr, _34, " + gt[1] + b", NULL, NULL>" in tree,
                "Unexpected if-conversion")
        require(b"gimple_call <.MASK_CALL, _3, fn, _2, _34>" in tree, "Unexpected masked call")
        print("Compared SSA name", gt[1].decode(), "in both dumps, GCC test expects _12")
    elif name == IFCVT:
        require(tree.count(b"<cond_expr,") == 2, "Expected two conditional expressions")
        print("Two conditional expressions in both dumps")
    else:
        check_table(left, right, word)
    if left == right:
        print("Assembly identical", sha256(left).hexdigest())
    else:
        require(not fixed, "Different assembly with a fixed random seed")
        print("Unseeded assembly differs, comparing again with fixed random seed")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="GCC source tree containing gcc/testsuite")
    root = parser.parse_args().source / "gcc/testsuite"
    # vect-fncall-mask.c is explicitly AArch64-only in Debian GCC 14.
    # On amd64 run an upstream target-independent if-conversion test.
    vector, flag, word = target()
    for name in (vector, GOMP):
        print(sha256((root / name).read_bytes()).hexdigest(), name)
    for extra in ([], ["-flto", "-ffat-lto-objects"]):
        options = [*extra, "-ftree-vectorize", "-fno-tree-loop-distribute-patterns",
                   "-fno-vect-cost-model", "-fno-common", "-O2", "-fdump-tree-vect-details",
                   flag, "-fdump-tree-ifcvt-raw", "-Ofast"]
        for fixed in (False, True):
            reproduce(root, vector, options, fixed, word)
    for standard in ("c++98", "c++14", "c++17", "c++20"):
        for fixed in (False, True):
            reproduce(root, GOMP, ["-fmessage-length=0", "-std=" + standard, "-fopenmp",
                                   "-fdump-tree-gimple", "-ffat-lto-objects", "-fno-ident"], fixed, word)
