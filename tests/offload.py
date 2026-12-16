#!/usr/bin/env python3
"""Reproduce AArch64 scan failures on both compilers without editing the GCC tests."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess as sp
from tempfile import TemporaryDirectory

VECT = "gcc.dg/vect/vect-fncall-mask.c"
GOMP = "g++.dg/gomp/declare-target-3.C"
BINDIR = Path(os.getenv("IGCC_BINDIR", "/usr/bin")).resolve()
ENV = dict(PATH="/usr/bin:/bin", LC_ALL="C", IGCC_CACHE="0", HOME=os.environ["HOME"])


def require(ok, name):
    if not ok:
        raise ValueError(name)


def reproduce(root, name, flags, fixed):
    src = root / name
    assembly = src.stem + ".s"
    args = [src.name, "-fdiagnostics-plain-output", *flags]
    if fixed:
        args.append("-frandom-seed=igcc")
    args.extend(["-S", "-o", assembly])
    tool, suffix = ("gcc", ".ifcvt") if name == VECT else ("g++", ".gimple")
    print(tool, "and i" + tool, *args)
    builds = []
    with TemporaryDirectory(prefix="igcc-dump-") as tmp:
        for compiler in (tool, "i" + tool):
            # Same filenames, same paths, no reuse of results from the first command.
            work = Path(tmp)
            (work / src.name).write_bytes(src.read_bytes())
            sp.run([(BINDIR if compiler.startswith("i") else Path("/usr/bin")) / compiler, *args], cwd=work, env=ENV, check=True)
            dump, = work.glob("*" + suffix)
            asm = work / assembly
            builds.append((dump.read_bytes(), asm.read_bytes()))
            for output in work.iterdir():
                if output.name != src.name:
                    output.unlink()
    (tree, left), (other_tree, right) = builds
    require(tree == other_tree, "Intermediate output differs")
    print(suffix, "identical", sha256(tree).hexdigest())
    if name == VECT:
        gt = re.search(rb"gimple_assign <gt_expr, (_\d+), _1, 1\.01e\+2, NULL>", tree)
        require(gt and b"gimple_assign <bit_not_expr, _34, " + gt[1] + b", NULL, NULL>" in tree,
                "Unexpected if-conversion")
        require(b"gimple_call <.MASK_CALL, _3, fn, _2, _34>" in tree, "Unexpected masked call")
        print("Compared SSA name", gt[1].decode(), "in both dumps, GCC test expects _12")
    else:
        def table(data):
            require(b"\n.offload_var_table:\n" in data, "Missing OpenMP variable table")
            return data.split(b"\n.offload_var_table:\n", 1)[1].split(b".section", 1)[0]
        require(table(left) == table(right), "Offload tables differ")
        variables = re.findall(rb"(?m)^\s*\.xword\s+([a-z])\s*$", table(left))
        require(sorted(variables) == [bytes([i]) for i in b"bcdefg"], "Unexpected offload table")
        print("Identical .offload_var_table with .xword:", b" ".join(variables).decode())
    if left == right:
        print("Assembly identical", sha256(left).hexdigest())
    else:
        require(not fixed, "Different assembly with a fixed random seed")
        print("Unseeded assembly differs, comparing again with fixed random seed")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="GCC source tree containing gcc/testsuite")
    root = parser.parse_args().source / "gcc/testsuite"
    for name in (VECT, GOMP):
        print(sha256((root / name).read_bytes()).hexdigest(), name)
    for extra in ([], ["-flto", "-ffat-lto-objects"]):
        options = [*extra, "-ftree-vectorize", "-fno-tree-loop-distribute-patterns",
                   "-fno-vect-cost-model", "-fno-common", "-O2", "-fdump-tree-vect-details",
                   "-march=armv8.2-a+sve", "-fdump-tree-ifcvt-raw", "-Ofast"]
        for fixed in (False, True):
            reproduce(root, VECT, options, fixed)
    for standard in ("c++98", "c++14", "c++17", "c++20"):
        for fixed in (False, True):
            reproduce(root, GOMP, ["-fmessage-length=0", "-std=" + standard, "-fopenmp",
                                   "-fdump-tree-gimple", "-ffat-lto-objects", "-fno-ident"], fixed)
