#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile the actual line-map implementation and exercise its public API on Apple silicon."""
import argparse
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer"))
from check_patch import CONFIG, MAP, HEADER, digest


def run(src, tmp, variants):
    if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        raise ValueError("this standalone configuration targets macOS arm64")
    cpp = src / "libcpp"
    original = cpp / "line-map.cc"
    if digest(original) != MAP or digest(cpp / "include/line-map.h") != HEADER:
        raise ValueError("unexpected GCC version")
    (tmp / "config.h").write_text(CONFIG)
    (tmp / "localedir.h").write_text('#define LOCALEDIR ""\n')
    flags = ["-I.", "-Ilibcpp/include", "-I" + str(src/"include"), "-I" + str(cpp/"include"), "-I" + str(cpp),
             "-O1", "-Wno-deprecated-declarations", "-fsanitize=address,undefined",
             "-fno-sanitize-recover=all"]
    names = ("xmalloc", "xexit", "hashtab")
    subprocess.run(["clang", "-std=gnu17", "-DHAVE_CONFIG_H", *flags, "-c",
                    *[src / "libiberty" / (name + ".c") for name in names]], cwd=tmp, check=True)
    staged = tmp / "libcpp/line-map.cc"
    header = tmp / "libcpp/include/line-map.h"
    header.parent.mkdir(parents=True)
    for variant in ("control", *variants):
        staged.write_bytes(original.read_bytes())
        header.write_bytes((cpp / "include/line-map.h").read_bytes())
        layers = {"control": (), "locorder": ("locindex", "locorder")}.get(variant, (variant,))
        for layer in layers:
            subprocess.run(["patch", "-F0", "-p1", "-i", HERE / (layer + ".patch")],
                           cwd=tmp, check=True, stdout=subprocess.PIPE)
        subprocess.run(["clang++", "-std=gnu++17", *flags, "-Wl,-dead_strip", "-o", variant,
                        HERE / "ranges.cc", staged, *[name + ".o" for name in names]], cwd=tmp, check=True)
        output = subprocess.check_output([tmp / variant], cwd=tmp, text=True)
        if output != "131073 locations verified\n":
            raise ValueError("incomplete run")
        print(variant, output.strip())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path, help="GCC source tree containing include, libcpp, libiberty")
    opts = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        run(opts.src.resolve(strict=True), Path(work).resolve(), ("locprobe", "locindex", "locorder", "location-index"))
