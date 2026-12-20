#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare host builds with the same GCC sources, target options and bench inputs."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "locations"))
from probe import load, require
from check_filter import check_frontends
from packages import verify_stages

REF = HERE.parent / "locations/full"


def hashes(path):
    result = {}
    for row in path.read_text().splitlines():
        require(re.fullmatch("[a-f0-9]{64}  [a-zA-Z0-9./_-]+", row) and row[66:] not in result, path)
        result[row[66:]] = row[:64]
    return result


def check(directory):
    name = directory.name
    baseline = hashes(REF / "unstripped.sha256")
    labels = ("portable", name)
    bins = {v: hashes(directory / (v + ".sha256")) for v in labels}
    for v in labels:
        require(set(bins[v]) == {"cc1", "cc1plus"}, "missing compiler")
    require(all(h == baseline["bolt/final/" + k] for k, h in bins["portable"].items()), "control")
    require(bins["portable"]["cc1plus"] != bins[name]["cc1plus"], "same binary")
    targets = hashes(directory / "target.sha256")
    require(set(targets) == {v + s for v in labels for s in (".macros", ".target")}, "target checks")
    for suffix in (".target", ".macros"):
        require(targets["portable" + suffix] == targets[name + suffix], "changed user flags")
    if name in ("v3", "train", "full"):
        for v in labels:
            build = hashes(directory / (v + ".build"))
            require(set(build) == {k for k in baseline if not k.endswith(".fdata")}, "build records")
            require(all(build["bolt/final/" + k] == h for k, h in bins[v].items()), "unrelated BOLT data")
            if v == "portable":
                require(all(build[k] == baseline[k] for k in build), "control rebuild")
            elif name == "full":
                require(build["compiler.profdata"] == baseline["compiler.profdata"] and
                        build["build/gcc/cc1plus"] != baseline["build/gcc/cc1plus"], "full LTO control")
            else:
                require(all(build[k] != baseline[k] for k in ("compiler.profdata", "build/gcc/cc1plus")),
                        "unchanged training or binary")
    if name == "v3":
        changes = [s for s in (directory/"host.diff").read_text().splitlines()
                   if s.startswith(("+", "-")) and not s.startswith(("+++", "---"))]
        require(changes == ['-        tune="-march=x86-64 -mtune=generic"',
                            '+        tune="-march=x86-64-v3 -mtune=generic"'], "unexpected host changes")
    elif name == "full":
        changes = [s for s in (directory / "host.diff").read_text().splitlines()
                   if s.startswith(("+", "-")) and not s.startswith(("+++", "---"))]
        require(changes == [
            '-            flags="$host_flags -fprofile-use=$work/compiler.profdata -flto=thin"',
            '+            flags="$host_flags -fprofile-use=$work/compiler.profdata -flto=full"',
            '-                ldflags+=",--threads=$jobs,--thinlto-jobs=$thin_jobs"',
            '+                ldflags+=",--threads=$jobs,--lto-partitions=$thin_jobs"',
            '-            ldflags+=",--thinlto-cache-dir=$work/thin-cache"'], "unexpected full LTO changes")
    elif name == "train":
        require(hashes(directory / "training.sha256") ==
                {n: sha256((HERE/n).read_bytes()).hexdigest() for n in ("training.cc", "train.patch")},
                "different training job")
        require((directory/"qt-version").read_text().startswith("5.15."), "training Qt")
    elif name == "profile":
        inputs = hashes(directory / "input.sha256")
        require(inputs == {k: baseline[k] for k in ("build/gcc/cc1plus", "bolt/cc1plus.fdata",
                                                    "bolt/final/cc1plus")}, "wrong profile input")
        require(bins[name]["cc1"] == bins["portable"]["cc1"], "changed C compiler")
        training = hashes(directory / "training.sha256")
        require(set(training) == {"training.cc", "combined.fdata"} and training["training.cc"]
                == sha256((HERE/"training.cc").read_bytes()).hexdigest(), "training source")
        require((directory/"qt-version").read_text().startswith("5.15."), "training Qt")
    else:
        raise ValueError(name)
    report = load(directory / "qt.json")
    expected = {v: bins[v]["cc1plus"] for v in labels}
    result = check_frontends(*(dict(cc1plus=expected[v], variant=v) for v in labels), report)
    a, b = result["median_seconds"]
    wins = sum(y < x for x, y in zip(result["seconds"]["base"], result["seconds"]["candidate"]))
    print(f"{name} Qt {a:.4f}s -> {b:.4f}s ({b/a-1:+.3%}) {wins}/4")
    speed = load(directory / "speed.json")
    previous = load(REF / "speed.json")
    require(speed["driver_sha256"] == previous["driver_sha256"], "driver")
    for left, right in zip(speed["units"], previous["units"], strict=True):
        require(all(left[k] == right[k] for k in ("name", "mode", "flags", "bytes", "role", "sha256")),
                "changed benchmark input")
    verify_stages.verify_timing(directory, "speed.json", expected, 6)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*", default=["v3", "profile", "train"])
    for item in parser.parse_args().names:
        check(HERE / item)
