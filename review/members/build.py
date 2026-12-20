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
OPTIONS = {"default", "optbytes", "optpeek"}
SINGLE_SOURCE = {
    "options": ("tree", "c7e2d091cf2a0f9a002d41311fd01491e41b3b910797cf7d9694b761a4924721"),
    "macro": ("libcpp/macro", "db3ae481611cc8ee44d88aa190e00f1ff5b2287230982a4cb8dcfb98fd970f80"),
}
TOKENS = {"tokenmeter", "token8", "token32"}
IX86 = {"ixprobe", "ixreuse", "ixshadow"}
PATCHES = {
    "tokenmeter": "3cc78cfa7b3b53eba6e01791a63c6bf80bc93fe161322cb4328780690f8fb626",
    "token8": "9ae051c803de687c9a5c6a08e3f5eed43fa37198d7e6d17b6ea60fe3b46892b0",
    "token32": "4eba403e6a9a8f974b111d011bd1ad6080cd6d04235f7d2ef0ddf319c34addd0",
    "ixshadow": "7e79be91d2a0b611aef26afca9a0c6877f06093db8918428fd8b3e05845af675",
    "ixreuse": "04f7656dfa99bb357e4e9507e306e02df4862c2534c0e06560ffeccf33d6f8dc",
    "ixprobe": "b1e16e4af3730d6bc189770d9c682a3095c0e052cacfde19ea5c2eac0f3791df",
    "default": "2da13329a5531b17588caee56ed1f7a5e8bf5b7881d3de9cdcfc73dd165d066f",
    "optbytes": "f826c77b0dbab7d9f64d74a172f3d82e8ede276788bde0b09c2bf46d44586f76",
    "optpeek": "7da3152056cc0c7f22e0b2de1e258d08c3584a9c5895689d48b37a6fc7ad73f9",
    "fused": "f5429372c5cc31b93b3cf9cfc77474e340e9063a50a0831f13b988ce34c0ce00",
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


def use_private_roots(recipe, out, contents):
    """Put a private gengtype header first for this one quoted include."""
    commands = recipe.subprocess
    private = out / "generated"

    class WithRoots(commands):
        @staticmethod
        def run(args, **kwargs):
            if "-ivfsoverlay" in args:
                if args[-3] != "../../src/gcc/config/i386/i386-options.cc":
                    raise ValueError("unexpected overlay source")
                private.mkdir()
                (private / "gt-i386-options.h").write_bytes(contents)
                args.extend(["-iquote", str(private)])
            return commands.run(args, **kwargs)

    recipe.subprocess = WithRoots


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
    if variant in OPTIONS or variant in IX86:
        folder = "options"
    elif variant in TOKENS:
        folder = "cp-lexer"
    elif variant == "fused":
        folder = "macro"
    patches = [HERE.parent / folder / (v + ".patch") for v in layers]
    if walk.sha(manifest) != expected or any(walk.sha(p) != PATCHES[p.stem] for p in patches):
        raise ValueError("unexpected inputs")
    source = "src/gcc/cp/name-lookup.cc"
    files = [source, "optimize.log", "compiler.profdata", "build/gcc/cp/name-lookup.o",
             "build/gcc/cc1plus", "build/gcc/cc1plus-checksum.cc", "build/gcc/cc1plus-checksum.o"]
    stems = ["cp/name-lookup"]
    headers = {}
    if variant in IX86:
        extra = "src/gcc/config/i386/i386-options.cc"
        if walk.sha(work / extra) != "8ec8f8e24765e49104e897ea917e4a18cee3953b73f1405145fec52647221a69":
            raise ValueError("unexpected x86 options source")
        stems = ["i386-options"]
        files.extend([extra, "build/gcc/i386-options.o", "build/gcc/libbackend.a"])
        if variant in {"ixreuse", "ixshadow"}:
            # A full GCC build regenerates this root count with gengtype.
            # Mirror that specific change in the private Clang overlay only.
            header = "build/gcc/gt-i386-options.h"
            if walk.sha(work / header) != "d2d86737834e9f038f7475b3d4fd3cbd7154ed9e6fa7f43f85c3f3f407fa04e4":
                raise ValueError("unexpected x86 root table")
            body = (work / header).read_bytes()
            anchor = b"&target_attribute_cache[0],\n    1 * (3),"
            if body.count(anchor) != 1:
                raise ValueError("unexpected target_attribute_cache")
            headers["gt-i386-options.h"] = body.replace(anchor, anchor.replace(b"(3)", b"(6)"))
            files.append(header)
    elif variant in TOKENS:
        extra = "src/gcc/cp/parser.cc"
        if walk.sha(work / extra) != "fded0196d43094e6af0992abbcd0dd10ea734ed030f8a48d1afc12fec1592e9c":
            raise ValueError("unexpected C++ parser")
        stems = ["cp/parser"]
        files.extend([extra, "build/gcc/cp/parser.o"])
    elif folder in SINGLE_SOURCE:
        stem, fingerprint = SINGLE_SOURCE[folder]
        prefix = "" if stem.startswith("libcpp/") else "gcc/"
        extra = "src/" + prefix + stem + ".cc"
        if walk.sha(work / extra) != fingerprint:
            raise ValueError("unexpected source " + stem)
        stems = [stem]
        archive = "build/libcpp/libcpp.a" if not prefix else "build/gcc/libbackend.a"
        files.extend([extra, "build/" + prefix + stem + ".o", archive])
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
        recipe.ARCHIVES["i386-options"] = "libbackend.a"
        recipe.SOURCES["i386-options"] = "gcc/config/i386/i386-options.cc"
        (private / "cache").mkdir()
        for f in (work / "thin-cache").glob("llvmcache-*"):
            if f.is_file() and not f.is_symlink():
                shutil.copyfile(f, private / "cache" / f.name)
        try:
            if headers:
                use_private_roots(recipe, out, headers["gt-i386-options.h"])
            recipe.relink(work, out, stems, patches, release031=True)
        finally:
            if any(walk.sha(work / k) != v for k, v in before.items()):
                raise RuntimeError("input changed")
    binary = walk.sha(out / "cc1plus")
    if variant == "control" and binary != before["build/gcc/cc1plus"]:
        raise RuntimeError("control differs before BOLT")
    data = dict(base=before, manifest=expected, variant=variant, cc1plus=binary,
                jobs=jobs, patch=PATCHES.get(variant))
    if headers:
        deps = (out / "i386-options.d").read_text().split()
        if str(out / "generated/gt-i386-options.h") not in deps:
            raise ValueError("private roots header was not used")
        data["generated"] = {n: walk.sha(out / "generated" / n) for n in headers}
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
