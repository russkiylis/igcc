#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure two parser paths in one binary, in seeded balanced crossover blocks."""
from argparse import ArgumentParser
from dataclasses import dataclass
from typing import Callable
from hashlib import sha256
import json
from pathlib import Path
from platform import machine, system
from random import Random
from statistics import median
import re
import subprocess
from time import monotonic_ns

from compare import NAMES, cc, declarations


@dataclass(frozen=True)
class Workload:
    name: str
    selector: str
    marker: bytes
    cases: tuple
    defaults: tuple
    source: Callable[[str], str]
    flags: tuple


PARSER = Workload("parmtail", "IGCC_TEST_PARMTAIL", b"igcc-parmtail-mode=",
                  tuple(NAMES), ("n8","n256","n4096"), lambda name: declarations(NAMES[name]),
                  tuple(cc.options(None,None)))


def schedule(names, rounds, seed):
    if (type(rounds) is not int or rounds not in range(2,65,2) or not names
            or len(set(names)) != len(names)):
        raise ValueError("require distinct inputs and even 2..64 pairs per input")
    rng = Random(seed)
    for block in range(rounds//2):
        order = list(names)
        rng.shuffle(order)
        for name in order:
            first = rng.getrandbits(1)
            yield block, name, (first, 1-first, 1-first, first)


def run(image, path, opts, work, side, negative, suite):
    dep, asm = work/"probe.d", work/"probe.s"
    for output in (dep, asm):
        output.unlink(missing_ok=True)
    mode = str(0 if negative else side)
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000", TMPDIR=str(work/"tmp"))
    env[suite.selector] = mode
    command = [image, *opts, "-MD", dep, "-MT", "probe.o", path, "-o", asm]
    start_cpu, start = cc.cpu(), monotonic_ns()
    child = subprocess.run(command, cwd=work, env=env, capture_output=True, timeout=180)
    times = [monotonic_ns()-start, cc.cpu()-start_cpu]
    marker = suite.marker + mode.encode() + b"\n"
    if (child.returncode or child.stdout or child.stderr.count(marker) != 1
            or child.stderr.count(suite.marker) != 1
            or b"internal compiler error" in child.stderr):
        raise ValueError((path.name, side, child.returncode, child.stderr[:300]))
    if not dep.stat().st_size or not asm.stat().st_size:
        raise ValueError("empty compiler product")
    diagnostics = child.stderr.replace(marker, b"")
    return times, [sha256(diagnostics).hexdigest(), cc.digest(asm), cc.digest(dep)]


def summarize(data, names):
    chosen = [r for r in data["blocks"] if r["case"] in names]
    result = {}
    for j, key in enumerate(("wall", "cpu")):
        ab, ba, blocks, lengths = [], [], {}, []
        for row in chosen:
            a, b = blocks.setdefault(row["id"], ([], []))
            for i in (0,2):
                x, y = (t[j] for t in row["times"][i:i+2])
                if row["order"][i]:
                    x, y = y, x
                    ba.append(y/x)
                else:
                    ab.append(y/x)
                a.append(x)
                b.append(y)
                lengths.append(x)
        paired = ab + ba
        aggregate = [sum(b)/sum(a) for a,b in blocks.values()]
        result[key] = dict(pairs=len(paired), wins=sum(r < 1 for r in paired),
                           median_ratio=median(paired), ab=median(ab), ba=median(ba),
                           baseline_ms=median(lengths)/1e6, median_block_ratio=median(aggregate),
                           block_min=min(aggregate), block_max=max(aggregate))
    return result


def verify(data, suite=PARSER):
    if data.get("suite", "parmtail") != suite.name:
        raise ValueError("wrong experiment")
    def digest(value):
        return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)
    if not digest(data["image"]) or type(data["negative"]) is not bool or type(data["seed"]) is not int:
        raise ValueError("image or run options")
    if set(data["inputs"]) != set(data["products"]):
        raise ValueError("workload identity")
    for name, source in data["inputs"].items():
        outputs = data["products"][name]
        if name not in (*suite.cases, *cc.QT) or not digest(source) or len(outputs) != 3 or not all(map(digest, outputs)):
            raise ValueError("bad input or result")
        if name in suite.cases and source != sha256(suite.source(name).encode()).hexdigest():
            raise ValueError("synthetic input changed")
    expected = list(schedule(data["inputs"], data["rounds"], data["seed"]))
    if len(expected) != len(data["blocks"]):
        raise ValueError("wrong block count")
    for (block, name, order), row in zip(expected, data["blocks"]):
        if (block, name, order) != (row["id"], row["case"], tuple(row["order"])):
            raise ValueError("wrong order")
        if len(row["times"]) != 4 or not all(len(pair) == 2 and all(type(t) is int and t > 0 for t in pair)
                                             for pair in row["times"]):
            raise ValueError("wrong timing")
    names = list(data["inputs"])
    stats = {k:summarize(data, [k]) for k in names}
    qt = [k for k in names if k in cc.QT]
    if qt:
        stats["qt"] = summarize(data, qt)
    return stats


def main(suite=PARSER):
    cli = ArgumentParser(description=f"Compare {suite.name} paths in one binary with balanced crossover blocks.")
    cli.add_argument("image", type=Path)
    cli.add_argument("work", type=Path)
    cli.add_argument("--source", type=Path)
    cli.add_argument("--private", type=Path)
    cli.add_argument("--sysroot", type=Path, default=Path("/"))
    cli.add_argument("--rounds", type=int, default=12)
    cli.add_argument("--seed", type=int, default=162053)
    cli.add_argument("--negative", action="store_true", help="run the control path on both sides")
    cli.add_argument("--cases", nargs="+", choices=(*suite.cases,*cc.QT))
    args = cli.parse_args()
    source = args.source.resolve(strict=True) if args.source else None
    names = args.cases or list(suite.defaults) + (list(cc.QT) if source else [])
    plan = list(schedule(names, args.rounds, args.seed))
    image, work = args.image.resolve(strict=True), args.work.resolve()
    if (source is None and any(k in cc.QT for k in names)) or (source and work.is_relative_to(source)):
        cli.error("Qt cases require a separate source directory")
    plain = list(suite.flags)
    qt = cc.options(args.sysroot.resolve(), source, args.private.resolve() if args.private else None)
    data = dict(suite=suite.name, image=cc.digest(image), host=[system(),machine()], negative=args.negative,
                rounds=args.rounds, seed=args.seed, inputs={}, products={}, blocks=[])
    work.mkdir(mode=0o700)
    (work/"tmp").mkdir(mode=0o700)
    paths = {}
    for name in names:
        if name in suite.cases:
            path = work/(name+".cc")
            path.write_text(suite.source(name))
        else:
            path = source/cc.QT[name]
        data["inputs"][name] = cc.digest(path)
        paths[name] = path

    def measure(name, side):
        timing, products = run(image, paths[name], plain if name in suite.cases else qt, work, side, args.negative, suite)
        if data["products"].setdefault(name, products) != products:
            raise ValueError("different diagnostics, assembly or dependencies: " + name)
        return timing

    for name in names:
        for side in (0,1):
            measure(name, side)
    for block, name, order in plan:
        times = [measure(name, side) for side in order]
        data["blocks"].append(dict(id=block, case=name, order=order, times=times))
    if data["image"] != cc.digest(image) or any(data["inputs"][n] != cc.digest(p) for n,p in paths.items()):
        raise ValueError("image or input changed")
    stats = verify(data, suite)
    with (work/"report.json").open("x") as report:
        json.dump(data, report, indent=2)
        report.write("\n")
    print("A/A" if args.negative else "A/B", "seed", args.seed, "rounds", args.rounds)
    for name, metrics in stats.items():
        for kind, s in metrics.items():
            print(f"{name:10} {kind:4} {s['median_ratio']:.6f} {s['wins']}/{s['pairs']} "
                  f"AB={s['ab']:.6f} BA={s['ba']:.6f} block={s['median_block_ratio']:.6f} "
                  f"range=[{s['block_min']:.6f},{s['block_max']:.6f}] base={s['baseline_ms']:.2f}ms")


if __name__ == "__main__":
    main()
