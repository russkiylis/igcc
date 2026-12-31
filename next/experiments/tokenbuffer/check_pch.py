#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check each image's own PCH writer and reader against a plain include."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from edges import source
from measure import digest


def run(image, work, checking):
    flags = ["-quiet", "-nostdinc", "-std=gnu++20", "-O2", "-fPIC",
             "-frandom-seed=1", f"-fchecking={checking}"]
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000", TMPDIR=str(work))

    def compile_one(args):
        p = subprocess.run([image, *flags, *args], cwd=work, capture_output=True, env=env, timeout=120)
        if p.returncode or p.stdout or b"internal compiler error" in p.stderr:
            raise ValueError((p.returncode, p.stderr[:320]))
        return p.stderr

    header = work / "header.hpp.gch"
    header.unlink(missing_ok=True)
    compile_one(["test.cc", "-o", "plain.s"])
    compile_one(["--output-pch", header.name, "header.hpp", "-o", "create.s"])
    diag = compile_one(["-H", "-Werror=invalid-pch", "-fpch-deps", "-MD", "read.d", "-MT", "test.o",
                        "test.cc", "-o", "read.s"])
    if not any(line.startswith(b"! ") and line.endswith(b"header.hpp.gch") for line in diag.splitlines()):
        raise ValueError(("PCH not loaded", diag[:320]))
    assembly = digest(work / "read.s")
    if (not header.stat().st_size or not (work / "read.s").stat().st_size
            or assembly != digest(work / "plain.s") or not (work / "read.d").stat().st_size):
        raise ValueError("missing output or PCH changed assembly")
    return (assembly, digest(work / "read.d"), diag), header.stat().st_size


def check(images, work):
    (work / "test.cc").write_text('#include "header.hpp"\nint use() {return size();}\n')
    result = {}
    for name in ("aliases-100000", "aliases-150000", "empty-349526"):
        text = source(name)
        if name.startswith("empty-"):
            text += "int size(){return 7;}\n"
        (work / "header.hpp").write_text("#pragma once\n" + text)
        for level in (0, 2):
            first, second = (run(image, work, level) for image in images)
            if first[0] != second[0]:
                raise ValueError(("different products", name, level))
            result[f"{name}-checking{level}"] = {"base_bytes": first[1], "trial_bytes": second[1]}
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("trial", type=Path)
    args = parser.parse_args()
    images = [p.resolve(strict=True) for p in (args.control, args.trial)]
    if digest(images[0]) == digest(images[1]):
        parser.error("need distinct compilers")
    with TemporaryDirectory() as root:
        print(json.dumps(check(images, Path(root).resolve()), indent=2))
