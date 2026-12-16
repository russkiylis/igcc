#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replace only cp/name-lookup.o in a private replay of the trusted 0.4.0 amd64 build."""
import argparse
from importlib import util
import json
from pathlib import Path
import shutil
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEC = util.spec_from_file_location("build_walk", ROOT / "review/walk/build.py")
walk = util.module_from_spec(SPEC)
SPEC.loader.exec_module(walk)

PATCHES = {
    "counts": "3fc74780c77cf1efe9da8bdb3eb287b5ae37f0dd08fb9b38810c40ba9e8388c9",
    "pivot": "3e8569946e6c4f69518f5784489697397192eab3bd02b03bd87bcf03276db53a",
    "fields": "1540960ebbc8c07b864d822461f6fb664e8d932ff7cc13760732d4143726b7e2",
}
SOURCES = "f644f413d4d7a85b3050b1ced8e1adead603c6a970cfc314f894db778acd9325"


def build(work, out, variant, jobs):
    if out.exists() or any(out.is_relative_to(p) for p in (work, ROOT)):
        raise ValueError("choose a new directory outside both trees")
    name, expected = walk.MANIFEST["040"]
    manifest = ROOT / "patches" / name
    patches = [] if variant == "control" else [HERE / (variant + ".patch")]
    if walk.sha(manifest) != expected or (patches and walk.sha(patches[0]) != PATCHES[variant]):
        raise ValueError("unexpected inputs")
    source = "src/gcc/cp/name-lookup.cc"
    files = [source, "optimize.log", "compiler.profdata", "build/gcc/cp/name-lookup.o",
             "build/gcc/cc1plus", "build/gcc/cc1plus-checksum.cc", "build/gcc/cc1plus-checksum.o"]
    before = {p: walk.sha(work / p) for p in files}
    if before[source] != SOURCES:
        raise ValueError("unexpected source")
    out.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix="cache-") as tmp:
        private = Path(tmp)
        recipe = walk.load(ROOT, manifest, private, jobs)
        (private / "cache").mkdir()
        for f in (work / "thin-cache").glob("llvmcache-*"):
            if f.is_file() and not f.is_symlink():
                shutil.copyfile(f, private / "cache" / f.name)
        try:
            recipe.relink(work, out, ["cp/name-lookup"], patches, release031=True)
        finally:
            if any(walk.sha(work / k) != v for k, v in before.items()):
                raise RuntimeError("input changed")
    binary = walk.sha(out / "cc1plus")
    if variant == "control" and binary != before["build/gcc/cc1plus"]:
        raise RuntimeError("control differs before BOLT")
    data = dict(base=before, manifest=expected, variant=variant, cc1plus=binary,
                jobs=jobs, patch=PATCHES.get(variant))
    (out / "verified.json").write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("variant", choices=["control", *PATCHES])
    ap.add_argument("--jobs", type=int, choices=walk.JOBS, default=4)
    opts = ap.parse_args()
    walk.limit()
    build(opts.work.resolve(strict=True), opts.out.resolve(), opts.variant, opts.jobs)
