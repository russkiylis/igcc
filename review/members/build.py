#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay selected C++ frontend objects from the trusted 0.4.0 amd64 build."""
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

FOLD = {"fold", "foldprobe", "fold4", "foldstore"}
LOCATIONS = {"locprobe", "locindex", "locorder"}
PATCHES = {
    "locorder": "53402b1bda15eba5e2413d388a29101e1d98a742df116b3d279e173552b1d490",
    "locindex": "0c981e5cfbd4f04b27f834a1c5cabae9ce9a6a3ea13eb48841535c56494d93eb",
    "locprobe": "ae9f5c70495637a998219babd93b887fae1629debf2b946a570511b95884534f",
    "foldprobe": "2ca4049e4ffa7b196a636f025ee8f900f587876eafe7b955890493a9dc0ecbb2",
    "fold4": "c9a6f6a75fd60aa17a98844f3257dd7f43a169fae739f9eb4215e2d22f1f4de3",
    "foldstore": "288bb3200b036e232c5b1a0237eb3ec46f4c4e8859f03f9590257aa460837fcc",
    "fold": "4fa136bf76b781613e48d83520fca77242760d6cfd705b2cf33e24fc50eee86b",
    "filter": "43ffe2057035c33befc7d3a6947d4ce551eccfffd7669b5ba44b75b50c51e8f0",
    "shadow": "9308e0703a31670b968b89fa2bb1595bfb941e679abb1320ab3f9fd04605b1f3",
    "counts": "3fc74780c77cf1efe9da8bdb3eb287b5ae37f0dd08fb9b38810c40ba9e8388c9",
    "pivot": "3e8569946e6c4f69518f5784489697397192eab3bd02b03bd87bcf03276db53a",
    "fields": "1540960ebbc8c07b864d822461f6fb664e8d932ff7cc13760732d4143726b7e2",
}
SOURCES = "f644f413d4d7a85b3050b1ced8e1adead603c6a970cfc314f894db778acd9325"


EXTRA = {
    "cp/class": "675aed2faee98b1d690521875e81a46ea80dd8d873e03d5d251cd88d2ade6b07",
    "cp/semantics": "3b03bd82cbb4af2d24fed8d2ea5f213cd0dbdcd6f807e8f7245fb91f400c9c87",
}


def build(work, out, variant, jobs):
    if out.exists() or any(out.is_relative_to(p) for p in (work, ROOT)):
        raise ValueError("choose a new directory outside both trees")
    name, expected = walk.MANIFEST["040"]
    manifest = ROOT / "patches" / name
    layers = [] if variant == "control" else [variant]
    if variant == "locorder":
        layers.insert(0, "locindex")
    if variant == "shadow":
        layers.insert(0, "filter")
    folder = "fold" if variant in FOLD else "locations" if variant in LOCATIONS else "members"
    patches = [HERE.parent / folder / (v + ".patch") for v in layers]
    if walk.sha(manifest) != expected or any(walk.sha(p) != PATCHES[p.stem] for p in patches):
        raise ValueError("unexpected inputs")
    source = "src/gcc/cp/name-lookup.cc"
    files = [source, "optimize.log", "compiler.profdata", "build/gcc/cp/name-lookup.o",
             "build/gcc/cc1plus", "build/gcc/cc1plus-checksum.cc", "build/gcc/cc1plus-checksum.o"]
    stems = ["cp/name-lookup"]
    if variant in LOCATIONS:
        stems = ["libcpp/line-map"]
        extra = "src/libcpp/line-map.cc"
        if walk.sha(work / extra) != "398e05818ceda337d48716efb2792e1ef079407c4e2e4a935f94cb167510ae8e":
            raise ValueError("unexpected line map source")
        files.extend([extra, "build/libcpp/line-map.o", "build/libcpp/libcpp.a"])
    if variant in FOLD:
        stems = ["cp/cp-gimplify"]
        extra = "src/gcc/cp/cp-gimplify.cc"
        if walk.sha(work / extra) != "5a7da934f8d31e41adcf40017012d502c1701ed459d3e0a7acee8d98b2cb5cc3":
            raise ValueError("unexpected cp-gimplify source")
        files.extend([extra, "build/gcc/cp/cp-gimplify.o"])
    if "filter" in layers:
        stems.extend(EXTRA)
        for stem, fingerprint in EXTRA.items():
            if walk.sha(work / ("src/gcc/" + stem + ".cc")) != fingerprint:
                raise ValueError("unexpected source " + stem)
            files.extend(["src/gcc/" + stem + ".cc", "build/gcc/" + stem + ".o"])
    before = {p: walk.sha(work / p) for p in files}
    if before[source] != SOURCES:
        raise ValueError("unexpected source")
    out.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix="cache-") as tmp:
        private = Path(tmp)
        recipe = walk.load(ROOT, manifest, private, jobs)
        recipe.ARCHIVES["libcpp/line-map"] = recipe.LIBCPP
        (private / "cache").mkdir()
        for f in (work / "thin-cache").glob("llvmcache-*"):
            if f.is_file() and not f.is_symlink():
                shutil.copyfile(f, private / "cache" / f.name)
        try:
            recipe.relink(work, out, stems, patches, release031=True)
        finally:
            if any(walk.sha(work / k) != v for k, v in before.items()):
                raise RuntimeError("input changed")
    binary = walk.sha(out / "cc1plus")
    if variant == "control" and binary != before["build/gcc/cc1plus"]:
        raise RuntimeError("control differs before BOLT")
    data = dict(base=before, manifest=expected, variant=variant, cc1plus=binary,
                jobs=jobs, patch=PATCHES.get(variant))
    if len(layers) > 1 or variant == "filter":
        data["layers"] = {v: PATCHES[v] for v in layers}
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
