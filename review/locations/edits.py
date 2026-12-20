#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay the fresh Qt changes and render results for the installed experimental package."""
from argparse import ArgumentParser
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "bench/edit"))
from three import LABELS, MODES, chart, require, saving, summarize


def render(steps, ru, version="0.4.1~exp3"):
    title = f"Qt 5.15   /   igcc {version}   /   Ryzen 5 3600"
    subtitle = ("C++20 · Debug · Ninja -j6 · mold · Без PCH, unity и попаданий в кеш" if ru else
                "C++20 · Debug · Ninja -j6 · mold · No PCH, unity or cache hits")
    note = ("Медианы четырёх сборок. У каждой группы своя шкала. Короче — быстрее." if ru else
            "Medians of four builds. Each group has its own scale. Shorter is faster.")
    groups = [(label[ru], "", [row[m]["ms"] / 1000 for m in ("gcc", "igcc", "clang")])
              for label, row in zip(LABELS[:-1], list(steps.values())[:-1], strict=True)]
    return chart(title, subtitle, groups, note, ru)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--version", choices=["exp3", "exp5", "exp6"], default="exp3")
    args = parser.parse_args()
    folder = HERE if args.version == "exp3" else HERE.parent / "options"
    subdir = "full" if args.version == "exp3" else "x86"
    if args.version == "exp6":
        folder, subdir = folder / "visibility", "."
    data = json.loads((folder / subdir / "qt-edit-Debug.json").read_text())
    version = "0.4.1~" + args.version
    results = summarize(data, "ryzen", version=version)
    print("Seconds", *MODES, "saved vs GCC")
    for name, row in results.items():
        print(name, *(f"{row[m]['ms']/1000:.3f}" for m in MODES), f"{saving(row):+.2f}%")
    for ru in (False, True):
        drawing = render(results, ru, version)
        path = folder / ("qt-ru.svg" if ru else "qt.svg")
        if args.write:
            path.write_text(drawing)
        require(path.read_text() == drawing, str(path))
