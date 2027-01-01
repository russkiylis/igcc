#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate a matched pair with constant C++ folding and memory policy."""
from importlib.util import module_from_spec, spec_from_file_location
from mmap import ACCESS_READ, mmap
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


shared = load("stackx_shared", HERE.parent / "slots/check.py")
recipe = load("stackx_source", HERE / "generate.py")
need = shared.need
PAIRS = {("base", "duo"), ("base", "trio"), ("duo", "trio")}
MARKERS = (b"igcc-stackx-", b"igcc-iramove-", b"igcc-callprefix-", b"igcc-costrow-",
           b"IGCC_TEST_")


def image(work, folder):
    hashes = shared.manifest_hashes(work, folder, recipe.UNITS)
    mode = (folder / "mode").read_text()
    need(mode in {m + "\n" for pair in PAIRS for m in pair}, "expected a non-instrumented compiler")
    mode = mode.strip()
    root = (work / "src-igcc").resolve(strict=True)
    for name, source in recipe.render(root, mode).items():
        need((folder / (name + ".cc")).read_bytes() == source.encode(), "unexpected recipe")
    with (folder / "cc1plus").open("rb") as stream, mmap(stream.fileno(), 0, access=ACCESS_READ) as binary:
        need(all(binary.find(key) < 0 for key in MARKERS), "experiment in production image")
    return dict(hashes, stackx=mode)


def pair(a):
    base = image(a.worktree, a.base)
    trial = image(a.worktree, a.trial)
    modes = base["stackx"], trial["stackx"]
    need(modes in PAIRS, "wrong comparison")
    for key in ("cp-gimplify.cc", "ggc-page.cc", "ggc-common.cc", "compiler.profdata"):
        need(base[key] == trial[key], "inconsistent frontend, memory policy or profile")
    expected = set()
    for i, family in enumerate((recipe.UNITS[:2], recipe.UNITS[2:3])):
        if recipe.MODES[modes[0]][i] != recipe.MODES[modes[1]][i]:
            expected.update(family)
    changed = {name for name in recipe.UNITS if base[name + ".cc"] != trial[name + ".cc"]}
    need(expected == changed, "unexpected backend changes")
    need(all(base[name + ".o"] != trial[name + ".o"] for name in changed),
         "a changed source has an identical object")
    need(base["cc1plus"] != trial["cc1plus"], "identical compiler images")
    return {"base": base, "leaf": trial}


def label(images):
    return "pilot3-stackx-" + images["base"]["stackx"] + "-" + images["leaf"]["stackx"]


if __name__ == "__main__":
    shared.run(__doc__, validate=pair, describe=label)
