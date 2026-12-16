#!/usr/bin/env python3
"""Isolate seed-dependent GCC LTO section names in one disposable Ninja Release rule."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import re
import tempfile

from common import run, source
from suite import isolate, seed_lto_rules


def inspect(path):
    data = path.read_bytes()
    suffixes = re.findall(rb"\.gnu\.lto_[^\0\n]+\.([0-9a-f]{1,16})\0", data)
    if len(set(suffixes)) != 1:
        raise RuntimeError("expected a single suffix in all LTO sections")
    suffix = suffixes[0]
    needle = b"."+suffix+b"\0"
    if data.count(needle) != len(suffixes):
        raise RuntimeError("ambiguous suffix")
    return dict(raw=sha256(data).hexdigest(), suffix=suffix.decode(), sections=len(suffixes),
                masked=sha256(data.replace(needle, b"."+b"0"*len(suffix)+b"\0")).hexdigest())


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--candidate", action="append", default=[], help="name=/absolute/COMPILER_PATH")
    opts = p.parse_args()
    with tempfile.TemporaryDirectory(dir="/var/tmp", prefix="igcc-seed-") as temp:
        root = Path(temp)
        src = source("ninja-build")
        obj = "CMakeFiles/libninja.dir/src/build.cc.o"
        run("cmake", "-S", src, "-B", root, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
            "-DBUILD_TESTING=OFF", "-DCMAKE_C_COMPILER=/usr/bin/gcc", "-DCMAKE_CXX_COMPILER=/usr/bin/g++")
        envs = {"stock1": {}, "stock2": {}}
        paths = isolate(root, [arg.split("=", 1) for arg in opts.candidate])
        if envs.keys() & paths.keys():
            p.error("reserved label")
        envs.update({k: {"COMPILER_PATH": v} for k, v in paths.items()})
        rules = root/"build.ninja"
        original = rules.read_text()
        seeded, seeds = seed_lto_rules(original)
        data = dict(object=obj, source=src.name, seed=seeds[obj], epoch=1760000000)
        for name, text in (("default", original), ("seeded", seeded)):
            rules.write_text(text)
            data[name] = rows = {}
            for key, env in envs.items():
                run("ninja", "-C", root, "-t", "clean", obj)
                run("ninja", "-C", root, obj, env=env | {"SOURCE_DATE_EPOCH": str(data["epoch"])})
                rows[key] = inspect(root/obj)
        if len({v["raw"] for v in data["seeded"].values()}) != 1:
            raise RuntimeError("seeded LTO objects differ")
        opts.output.write_text(json.dumps(data, indent=2)+"\n")
        for key in ("default", "seeded"):
            hashes = data[key].values()
            print(key, "distinct objects", len({v["raw"] for v in hashes}),
                  "after masking only suffixes", len({v["masked"] for v in hashes}))


if __name__ == "__main__":
    main()
