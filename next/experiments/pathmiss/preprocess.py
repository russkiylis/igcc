#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure preprocessing only on pinned Qt inputs using a switched pathmiss image."""
from argparse import ArgumentParser
import json
from pathlib import Path
from platform import machine, system
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "qtscreen"))
import run as qt


def measure(args):
    image = args.image.resolve(strict=True)
    source = args.source.resolve(strict=True)
    if qt.cc.digest(source / "QmlPuppetCommunication.cmake") != qt.MANIFEST["cmake"]:
        raise ValueError("need the pinned Qt source tree")
    names = qt.GROUPS[args.group]
    paths = {name: source / qt.CASES[name] for name in names}
    inputs = {k: qt.cc.digest(p) for k, p in paths.items()}
    if inputs != {k: qt.MANIFEST["hashes"][qt.CASES[k]] for k in names}:
        raise ValueError("source changed")
    order = list(qt.schedule(names, args.rounds, args.seed))
    private = args.private.resolve(strict=True) if args.private else None
    options = [*qt.cc.options(args.sysroot.resolve(), source, private), "-E"]
    if args.uncanonical:
        options.append("-fno-canonical-system-headers")
    suite = qt.Workload("pathmiss", "IGCC_TEST_PATHMISS", b"igcc-pathmiss-mode=",
                        (), (), lambda name: "", ())
    signature = qt.cc.digest(image)
    data = dict(cmake=qt.MANIFEST["cmake"], images=[signature, signature],
                host=[system(), machine()], group=args.group, inputs=inputs,
                products={}, blocks=[], switch="pathmiss", negative=args.negative,
                rounds=args.rounds, seed=args.seed)
    with TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        (work / "tmp").mkdir()

        def run(name, side):
            times, products = qt.switched_run(image, paths[name], options, work,
                                              side, args.negative, suite)
            if data["products"].setdefault(name, products) != products:
                raise ValueError(("diagnostics, preprocessed source or dependencies differ", name))
            return times

        for name in names:
            run(name, 0)
            run(name, 1)
        for block, name, sides in order:
            timings = [run(name, side) for side in sides]
            data["blocks"].append(dict(id=block, case=name, order=sides, times=timings))
    if signature != qt.cc.digest(image) or inputs != {k: qt.cc.digest(p) for k, p in paths.items()}:
        raise ValueError("image or input changed")
    stats = qt.verify(data)
    # Keep the preprocessing report distinct from full compile reports.
    return dict(stage="preprocess", canonical=not args.uncanonical, summary=stats[args.group], timed=data)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--sysroot", type=Path, default=Path("/"))
    parser.add_argument("--private", type=Path)
    parser.add_argument("--group", choices=qt.GROUPS, default="all")
    parser.add_argument("--rounds", type=int, default=4)
    parser.add_argument("--seed", type=int, default=162273)
    parser.add_argument("--negative", action="store_true")
    parser.add_argument("--uncanonical", action="store_true")
    args = parser.parse_args()
    if args.report.exists():
        parser.error("choose a new report file")
    report = measure(args)
    with args.report.open("x") as file:
        json.dump(report, file, indent=2)
        file.write("\n")
    print(json.dumps(report["summary"], sort_keys=True))
