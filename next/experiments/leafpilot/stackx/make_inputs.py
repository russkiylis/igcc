#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recreate the two preprocessed inputs from Qt Creator 16.0.1 and igcc exp2."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import lzma
import os
import sys

import large

# Use the same archive checks, recorded commands, tool and environment as the
# original Lua compilation harness. Import family first to set up its paths.
sys.path.insert(0, str(large.PILOT))
from stage import EXP2

sys.path.insert(0, str(large.PILOT.parent / "heap"))
import family
from creator import group, unpack
import pressure as p

INPUTS = {"settings": large.SETTINGS, "gui": large.GUI}


def verify_tool():
    large.need(large.digest(p.TOOL.resolve(strict=True)) == EXP2["cxx"], "expected the exp2 C++ driver")
    large.need(p.compiler(p.TOOL) == {"cc1plus": EXP2["cc1plus"], "target": "x86_64-linux-gnu"},
               "expected the exp2 x86-64 C++ compiler")


def preprocess(job, root, expected):
    large.need(job.source.is_relative_to(root) and job.cwd.is_relative_to(root), "bad input tree")
    large.need(not any(flag.startswith(("-include-pch", "-fpch-preprocess", "-fplugin"))
                       for flag in job.flags), "unexpected preprocessor option")
    run = p.run([p.TOOL, *job.flags, "-E", job.source], job.cwd)
    large.need(not run.returncode and not run.stderr, "preprocessing failed or produced diagnostics")
    raw = run.stdout.replace(bytes(root), b"/source")
    large.need(sha256(raw).hexdigest() == expected, "preprocessed input changed")
    return lzma.compress(raw, preset=2)


def generate(archive, output):
    os.umask(0o077)
    large.need(os.geteuid() != 0, "run as an ordinary account")
    large.need(not output.exists() and not output.is_symlink(), "choose a new directory")
    archive = archive.resolve(strict=True)
    verify_tool()
    with TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp).resolve()
        unpack(root, archive)
        jobs, _ = group(root, "lua")
        large.need(tuple(job.source.stem for job in jobs) == family.CASES, "different Qt source set")
        selected = {job.source.stem: job for job in jobs if job.source.stem in INPUTS}
        result = {name: preprocess(selected[name], root, digest) for name, digest in INPUTS.items()}
    verify_tool()
    output.mkdir(mode=0o700)
    for name, payload in result.items():
        with (output / (name + ".ii.xz")).open("xb") as stream:
            stream.write(payload)
        print(name, INPUTS[name])


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    generate(args.archive, args.output)
