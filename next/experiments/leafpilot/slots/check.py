#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate a lean/slots pair and run the pilot smoke or 47-object Qt test."""
from argparse import ArgumentParser
from contextlib import chdir
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import shutil
import sys

PILOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PILOT))
from stage import (DRIVER, SIDES, check_source, digest, install_driver, need,
                   private, query, wrapper)

# The Qt fixture imports a different file named slots.py. Avoid registering
# this directory as a top-level package when both are used in one process.
spec = spec_from_file_location("allocator_recipe", PILOT / "slots/generate.py")
allocator = module_from_spec(spec)
spec.loader.exec_module(allocator)


def manifest_hashes(work, folder, units):
    private(folder)
    entries = ["mode", "cp-gimplify.cc", "cp-gimplify.o"]
    entries.extend(unit + suffix for unit in units for suffix in (".cc", ".o"))
    entries.extend(["cc1plus", "cxx", str(work / "native/compiler.profdata")])
    manifest = folder / "binary.sha256"
    need(not manifest.is_symlink(), "unexpected build manifest")
    rows = manifest.read_text().splitlines()
    need(len(rows) == len(entries), "unexpected build manifest size")
    hashes = {}
    for name, row in zip(entries, rows, strict=True):
        signature = digest(folder / name, elf=name == "cc1plus")
        need(row == f"{signature}  {name}", "incorrect build manifest entry")
        hashes[Path(name).name] = signature
    check_source(work / "src-igcc", folder, "cp-gimplify", False)
    need((folder / "cxx").read_text() == f'#!/bin/sh\nexec {DRIVER} -B{folder}/ "$@"\n',
         "unexpected build driver")
    return hashes


def check_allocator(work, folder, mode):
    root = work / "src-igcc"
    for unit, data in allocator.render(root.resolve(strict=True), mode).items():
        need((folder / (unit + ".cc")).read_bytes() == data.encode(), "wrong allocator recipe")


def image(work, folder):
    hashes = manifest_hashes(work, folder, ("ggc-page", "ggc-common"))
    mode = (folder / "mode").read_text()
    need(mode in {v + "\n" for v in allocator.MODES}, "bad allocator mode")
    mode = mode.strip()
    check_allocator(work, folder, mode)
    return dict(hashes, allocator=mode)


def pair(a):
    hashes = {side: image(a.worktree, folder) for side, folder in
              zip(SIDES, (a.base, a.trial), strict=True)}
    base, trial = (hashes[side] for side in SIDES)
    need(base["allocator"] == "base" and trial["allocator"] != "base", "wrong pair order")
    for key in ("cp-gimplify.cc", "compiler.profdata"):
        need(base[key] == trial[key], "different matched inputs")
    for key in ("ggc-page.cc", "ggc-page.o", "cc1plus"):
        need(base[key] != trial[key], "identical compiler inputs")
    return hashes


def make_drivers(a, *, validate=pair):
    hashes = validate(a)
    for side, folder in zip(SIDES, (a.base, a.trial), strict=True):
        root = a.kit / side
        (root / "libexec").mkdir(parents=True)
        exe = root / "libexec/cc1plus"
        shutil.copyfile(folder / "cc1plus", exe)
        exe.chmod(0o500)
        install_driver(root, hashes[side]["cc1plus"])
    return hashes


def selected(a, *, validate=pair):
    hashes = validate(a)
    drivers = {}
    private(a.kit)
    for side in SIDES:
        root = a.kit / side
        driver = root / "bin/ig++"
        alias = root / "bin/g++"
        exe = root / "libexec/cc1plus"
        for folder in (root, driver.parent, exe.parent):
            private(folder)
        need(list(exe.parent.iterdir()) == [exe] and not driver.is_symlink()
             and digest(exe, elf=True) == hashes[side]["cc1plus"]
             and driver.read_text() == wrapper(hashes[side]["cc1plus"])
             and alias.readlink() == Path("ig++"), "unexpected staged prefix")
        for cmd in (driver, alias):
            need(query(cmd, "-dumpmachine") == "x86_64-linux-gnu"
                 and query(cmd, "-dumpfullversion") == "16.2.0"
                 and query(cmd, "-print-prog-name=cc1plus") == str(exe),
                 "incorrect staged compiler selection")
        drivers[side] = driver
    return drivers, hashes, hashes


def label(hashes):
    return "foldreuse-slots-" + hashes["leaf"]["allocator"]


def main(a, *, validate=pair, describe=label):
    def select(options):
        return selected(options, validate=validate)

    os.umask(0o077)
    need(os.geteuid() != 0, "use an unprivileged account")
    for key in ("worktree", "base", "trial"):
        setattr(a, key, getattr(a, key).resolve(strict=True))
    a.output = a.output.absolute()
    protected = [a.base, a.trial, a.worktree / "src-igcc", a.worktree / "native"]
    if a.qt:
        protected.extend(path.resolve(strict=True) for path in a.qt)
    need(a.output.resolve() == a.output and not a.output.exists()
         and all(not a.output.is_relative_to(p) for p in protected), "choose a new output path")
    with TemporaryDirectory(dir=a.output.parent) as kit:
        a.kit = Path(kit)
        initial = make_drivers(a, validate=validate)
        if a.qt:
            import qt
            a.source, a.private, a.autogen = a.qt
            a.installed = False
            qt.main(a, select=select, variant=describe)
        else:
            import smoke
            a.output.mkdir()
            drivers, hashes, _ = select(a)
            with TemporaryDirectory(dir=a.output) as tmp, chdir(tmp):
                report = smoke.check([drivers[side] for side in SIDES])
            need(select(a) == (drivers, hashes, hashes), "compiler changed during smoke tests")
            with (a.output / "result.json").open("x") as out:
                json.dump(dict(report, schema=1, variant=describe(hashes), compilers=hashes),
                          out, indent=2)
                out.write("\n")
            print(json.dumps(report))
        need(validate(a) == initial, "build changed during validation")


def run(description=__doc__, *, validate=pair, describe=label):
    cli = ArgumentParser(description=description)
    for key in ("worktree", "base", "trial", "output"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--qt", nargs=3, type=Path, metavar=("SOURCE", "PRIVATE", "AUTOGEN"))
    cli.add_argument("--jobs", type=int, choices=range(1, 13), default=6)
    cli.add_argument("--pairs", type=int, choices=range(1, 13), default=2)
    cli.add_argument("--opt", choices=("0", "2"), default="0")
    try:
        main(cli.parse_args(), validate=validate, describe=describe)
    except Exception as error:
        tb = error.__traceback__
        while tb.tb_next:
            tb = tb.tb_next
        print("Kit test failed", type(error).__name__, Path(tb.tb_frame.f_code.co_filename).name,
              tb.tb_lineno, file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    run()
