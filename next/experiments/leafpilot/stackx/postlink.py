#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Train, reproduce or check an isolated pair of optimized stackx compilers."""
from argparse import ArgumentParser
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import shutil
import sys

import kit
import bolt
from stage import BOLT, DRIVER, SIDES, digest, need, private, query

shared = kit.shared
STANDARD = Path(__file__).resolve().parents[3] / "tools/standard.cc"


def read_inputs(a):
    os.umask(0o077)
    need(os.geteuid() != 0, "run as an ordinary account")
    for attr in ("worktree", "base", "trial"):
        setattr(a, attr, getattr(a, attr).resolve(strict=True))
    return kit.pair(a)


def destination(a, paths):
    a.output = a.output.absolute()
    protected = [a.base, a.trial, a.worktree / "native", a.worktree / "src-igcc", *paths]
    need(a.output == a.output.resolve() and not a.output.exists() and not a.output.is_symlink()
         and all(not a.output.is_relative_to(p) for p in protected), "choose a fresh private directory")


def validate(a):
    private(a.kit)
    profile_dir = a.kit / "profiles"
    private(profile_dir)
    need({p.name for p in profile_dir.iterdir()} == {"base.fdata", "leaf.fdata"},
         "unexpected profile directory")
    info = a.kit / "manifest.json"
    need(not info.is_symlink(), "unexpected manifest link")
    hashes = json.loads(info.read_text())
    need(set(hashes) == set(SIDES), "incomplete compiler pair")
    original = kit.pair(a)
    llvm = digest(bolt.LLVM.resolve(strict=True))
    for side in SIDES:
        before = original[side]
        after = hashes[side]
        need(set(after) == set(before) | BOLT, "unexpected post-link fields")
        expected = dict(before, pre_bolt=before["cc1plus"],
                        cc1plus=digest(a.kit / side / "libexec/cc1plus", elf=True),
                        fdata=digest(profile_dir / (side + ".fdata")),
                        prior=bolt.PRIOR, bolt=llvm, training="per-image")
        need(after == expected and after["pre_bolt"] != after["cc1plus"],
             "changed post-link input, output or profile")
    need(hashes["base"]["cc1plus"] != hashes["leaf"]["cc1plus"], "identical post-link images")
    return hashes


def select(a):
    drivers, metadata, _ = shared.selected(a, validate=validate)
    active = dict(metadata)
    if a.installed:
        import qt
        drivers["base"] = DRIVER
        image = Path(query(DRIVER, "-print-prog-name=cc1plus")).resolve(strict=True)
        active["base"] = dict(cxx=digest(DRIVER), cc1plus=digest(image, elf=True))
        need(active["base"] == qt.EXP2, "expected the original installed exp2")
    return drivers, metadata, active


def optimize(a):
    original = read_inputs(a)
    a.profile = a.profile.resolve(strict=True)
    need(digest(a.profile) == bolt.PRIOR, "expected the archived exp2 C++ profile")
    previous = None
    if a.replay:
        a.kit = a.replay.resolve(strict=True)
        previous = shared.selected(a, validate=validate)[1]
        a.replay = a.kit / "profiles"
        destination(a, [a.kit])
    else:
        a.train = a.train.resolve(strict=True)
        a.standard = a.standard.resolve(strict=True)
        destination(a, [a.train])
    llvm = digest(bolt.LLVM.resolve(strict=True))
    a.out = a.output
    a.out.mkdir()
    try:
        (a.out / "profiles").mkdir()
        with TemporaryDirectory(dir=a.out) as pre:
            a.kit = Path(pre)
            shared.make_drivers(a, validate=kit.pair)
            before = shared.selected(a, validate=kit.pair)
            need(before[1] == original, "inputs changed before post-link step")
            result = {side: bolt.optimize(a, side, original[side], bolt.PRIOR, llvm)
                      for side in SIDES}
            need(shared.selected(a, validate=kit.pair) == before and digest(a.profile) == bolt.PRIOR,
                 "inputs changed during post-link step")
            if previous is not None:
                need(previous == result, "profile replay did not reproduce the previous pair")
        a.kit = a.out
        with (a.out / "manifest.json").open("x") as stream:
            json.dump(result, stream, indent=2, sort_keys=True)
            stream.write("\n")
        need(shared.selected(a, validate=validate)[1] == result, "output changed after optimization")
    except BaseException:
        shutil.rmtree(a.out)
        raise
    print(json.dumps({side: result[side]["cc1plus"] for side in SIDES}, sort_keys=True))


def check(a):
    read_inputs(a)
    a.kit = a.kit.resolve(strict=True)
    protected = [a.kit, *(p.resolve(strict=True) for p in (a.qt or []))]
    destination(a, protected)
    need(a.qt or not a.installed, "--installed requires a Qt comparison")
    drivers, metadata, active = select(a)
    label = lambda images: kit.label(images) + "-bolt"
    if a.qt:
        import qt
        a.source, a.private, a.autogen = a.qt
        qt.main(a, select=select, variant=label)
    else:
        import smoke
        a.output.mkdir()
        with TemporaryDirectory(dir=a.output) as tmp, chdir(tmp):
            result = smoke.check([drivers[side] for side in SIDES])
        need(select(a) == (drivers, metadata, active), "compiler changed during smoke tests")
        with (a.output / "result.json").open("x") as out:
            json.dump(dict(result, schema=1, variant=label(metadata), compilers=metadata), out, indent=2)
            out.write("\n")
        print(json.dumps(result))


def main(argv=None):
    cli = ArgumentParser(description=__doc__)
    actions = cli.add_subparsers(required=True)
    build = actions.add_parser("build")
    test = actions.add_parser("check")
    for app in (build, test):
        for field in ("worktree", "base", "trial"):
            app.add_argument(field, type=Path)
    build.add_argument("profile", type=Path)
    build.add_argument("output", type=Path)
    profiles = build.add_mutually_exclusive_group(required=True)
    profiles.add_argument("--train", type=Path, help="extracted JsonCpp 1.9.6 tree")
    profiles.add_argument("--replay", type=Path, help="previous verified stackx post-link kit")
    build.add_argument("--standard", type=Path, default=STANDARD)
    build.set_defaults(action=optimize)
    test.add_argument("kit", type=Path)
    test.add_argument("output", type=Path)
    test.add_argument("--qt", nargs=3, type=Path, metavar=("SOURCE", "PRIVATE", "AUTOGEN"))
    test.add_argument("--installed", action="store_true")
    test.add_argument("--jobs", type=int, default=6, choices=range(1, 13))
    test.add_argument("--pairs", type=int, default=2, choices=range(1, 13))
    test.add_argument("--opt", choices=("0", "2"), default="0")
    test.set_defaults(action=check)
    args = cli.parse_args(argv)
    args.action(args)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        tb = error.__traceback__
        while tb.tb_next:
            tb = tb.tb_next
        print("Fusion post-link check failed", type(error).__name__,
              Path(tb.tb_frame.f_code.co_filename).name, tb.tb_lineno, file=sys.stderr)
        raise SystemExit(1) from None
