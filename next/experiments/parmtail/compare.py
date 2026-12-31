#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure a parser cursor on explicit parameter lists, then check error recovery."""
from argparse import ArgumentParser
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from platform import machine, system
from statistics import median

# Reuse the same cc1plus options, product checks and Qt cases as exprstack.
spec = spec_from_file_location("parser_helpers", Path(__file__).resolve().parents[1]/"exprstack/compare.py")
cc = module_from_spec(spec)
spec.loader.exec_module(cc)
WIDTHS = (1, 8, 64, 256, 1024, 4096)
NAMES = {f"n{n}": n for n in WIDTHS}
TOTAL = 32768


def declarations(width):
    if width not in WIDTHS:
        raise ValueError("unrecognised width")
    params = ", ".join(f"class T{k}" for k in range(width))
    return "".join(f"template<{params}> struct S{i};\n" for i in range(TOTAL // width))


def check(name, path, opts, work, images, rounds):
    before = cc.digest(path)
    rows, expected = [], None
    for i in range(-1, rounds):
        row = {}
        for side in list(images)[::1 if i % 2 == 0 else -1]:
            timing, product = cc.compile_one(images[side], path, opts, work, True)
            if expected is None:
                expected = product
            if product != expected:
                raise ValueError(("different assembly, dependencies or diagnostics", name, side, i))
            row[side] = timing
        if i >= 0:
            rows.append(row)
    if cc.digest(path) != before:
        raise ValueError("input changed")
    print(name, summary(rows), flush=True)
    return dict(input=before, products=expected, rows=rows)


def summary(rows):
    result = {}
    for j, key in enumerate(("wall", "cpu")):
        ratios = [r["tail"][j] / r["base"][j] for r in rows]
        result[key] = dict(median_ratio=median(ratios), wins=sum(r < 1 for r in ratios), pairs=len(rows))
    return result


def main():
    cli = ArgumentParser(description=__doc__)
    for key in ("control", "trial", "work"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--sysroot", type=Path, default=Path("/"))
    cli.add_argument("--private", type=Path)
    cli.add_argument("--source", type=Path, help="Qt Creator qmlcomm directory")
    cli.add_argument("--rounds", type=int, default=6)
    cli.add_argument("--cases", nargs="+", choices=(*NAMES,*cc.QT))
    cli.add_argument("--reverse", action="store_true", help="reverse case order")
    args = cli.parse_args()
    work = args.work.resolve()
    source = args.source.resolve() if args.source else None
    cases = args.cases or list(NAMES) + (list(cc.QT) if source else [])
    if args.rounds not in range(2, 65, 2) or len(set(cases)) != len(cases):
        cli.error("need even 2..64 rounds and unique case names")
    if (source is None and any(k in cc.QT for k in cases)) or (source and work.is_relative_to(source)):
        cli.error("Qt cases require a source directory separate from work")
    images = dict(base=args.control.resolve(strict=True), tail=args.trial.resolve(strict=True))
    data = dict(host=[system(), machine()], images={k:cc.digest(v) for k,v in images.items()},
                rounds=args.rounds, cases={}, diagnostics={})
    if len(set(data["images"].values())) != 2:
        cli.error("need distinct compiler images")
    plain = cc.options(None, None)
    qt = cc.options(args.sysroot.resolve(), source, args.private.resolve() if args.private else None)
    work.mkdir(mode=0o700)
    (work/"tmp").mkdir(mode=0o700)
    for name in cases[::-1] if args.reverse else cases:
        if name in NAMES:
            path = work/(name+".cc")
            path.write_text(declarations(NAMES[name]))
            opts = plain
        else:
            path, opts = source/cc.QT[name], qt
        data["cases"][name] = check(name, path, opts, work, images, args.rounds)
    from diagnostics import exercise
    data["diagnostics"] = exercise(cc, images, plain, work)
    if data["images"] != {k:cc.digest(v) for k,v in images.items()}:
        raise ValueError("compiler changed")
    with (work/"report.json").open("x") as out:
        json.dump(data, out, indent=2)
        out.write("\n")
    print("checked", len(data["diagnostics"]), "diagnostic cases")


if __name__ == "__main__":
    main()
