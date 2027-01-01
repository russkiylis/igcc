#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the pilot C++ and Qt checks with matching plain and cost-table compilers."""
from importlib.util import module_from_spec, spec_from_file_location
from mmap import ACCESS_READ, mmap
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


shared = load("shared_kit", HERE.parent / "slots/check.py")
recipe = load("costrow_recipe", HERE / "generate.py")
need = shared.need


def image(work, folder, mode):
    hashes = shared.manifest_hashes(work, folder, ("ira-costs",))
    need((folder / "mode").read_text() == mode + "\n", "wrong cost mode")
    root = (work / "src-igcc").resolve(strict=True)
    need((folder / "ira-costs.cc").read_bytes() == recipe.render(root, mode).encode(),
         "different cost recipe")
    with (folder / "cc1plus").open("rb") as stream, mmap(stream.fileno(), 0, access=ACCESS_READ) as binary:
        need(binary.find(b"igcc-costrow-") == -1
             and binary.find(b"IGCC_TEST_COSTROW") == -1, "audit or paired image in kit")
    return dict(hashes, costrow=mode)


def pair(a):
    base = image(a.worktree, a.base, "base")
    trial = image(a.worktree, a.trial, "trial")
    for key in ("cp-gimplify.cc", "compiler.profdata"):
        need(base[key] == trial[key], "mismatched control inputs")
    for key in ("ira-costs.cc", "ira-costs.o", "cc1plus"):
        need(base[key] != trial[key], "identical compiler inputs")
    return {"base": base, "leaf": trial}


if __name__ == "__main__":
    shared.run(__doc__, validate=pair, describe=lambda images: "foldreuse-costrow")
