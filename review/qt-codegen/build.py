#!/usr/bin/env python3
"""Rebuild the object size pass in an isolated copy of Debian GCC 14's backend."""
import argparse
from importlib import util
import json
from pathlib import Path
import shutil
import tempfile

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
SPEC = util.spec_from_file_location("gcc_build_walk", PROJECT / "review/walk/build.py")
walk = util.module_from_spec(SPEC)
SPEC.loader.exec_module(walk)

BASE = "3d0c224cf0626d5997b46914cec478fb75f11966ce1c32d4a6c36719b4385c51"
CHANGE = "1cf65e45485d4abc567d281735cf6fc6dab3511d00ff1be6a9c3ceb0dd8de940"


def run(work, out, variant, jobs, frontends):
    if out.exists() or out.is_relative_to(work) or out.is_relative_to(PROJECT):
        raise ValueError("Choose an unused output path outside both source trees")
    name, expected = walk.MANIFEST["040"]
    manifest = PROJECT / "patches" / name
    patch = HERE / "order.patch"
    if walk.sha(manifest) != expected or walk.sha(patch) != CHANGE:
        raise ValueError("Unexpected manifest or patch")
    src = "src/gcc/tree-object-size.cc"
    files = [src, "optimize.log", "compiler.profdata", "build/gcc/tree-object-size.o",
             "build/gcc/libbackend.a",
             *("build/gcc/" + exe + suffix for exe in frontends
               for suffix in ("", "-checksum.cc", "-checksum.o"))]
    before = {p: walk.sha(work / p) for p in files}
    if before[src] != BASE:
        raise ValueError("Unexpected source")
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="private-", dir=out) as tmp:
        private = Path(tmp)
        recipe = walk.load(PROJECT, manifest, private, jobs)
        recipe.ARCHIVES["tree-object-size"] = "libbackend.a"
        (private / "cache").mkdir()
        for f in (work / "thin-cache").glob("llvmcache-*"):
            if not f.is_symlink() and f.is_file():
                shutil.copyfile(f, private / "cache" / f.name)
        try:
            for exe in frontends:
                recipe.relink(work, out / (exe + "-build"), ["tree-object-size"],
                              [] if variant == "control" else [patch], exe=exe, release031=True)
                (out / exe).symlink_to(exe + "-build/" + exe)
        finally:
            if any(walk.sha(work / p) != digest for p, digest in before.items()):
                raise RuntimeError("Original input changed")
        info = dict(variant=variant, base=before, manifest=expected, jobs=jobs,
                    patch=None if variant == "control" else CHANGE,
                    frontends={exe: walk.sha(out / exe) for exe in frontends})
        (out / "verified.json").write_text(json.dumps(info, indent=2) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("variant", choices=("control", "ordered"))
    ap.add_argument("--jobs", type=int, choices=walk.JOBS, default=4)
    ap.add_argument("--cpp-only", action="store_true")
    args = ap.parse_args()
    walk.limit()
    run(args.work.resolve(strict=True), args.out.resolve(), args.variant, args.jobs,
        ["cc1plus"] if args.cpp_only else ["cc1plus", "cc1"])
