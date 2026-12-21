#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Render the GCC 16 Debug trial medians with the project's elapsed-time chart."""
from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import median
import sys

import compare

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE.parent/"tools"))
from igcc_bars import chart, require


def render(data, ru):
    require(data["config"] == "Debug" and data["steps"] == ["clean", "local", "public"]
            and data["jobs"] == 6 and data["rounds"] == 4 and data["units"] == 17,
            "expected the four-round Debug report")
    labels = ["gcc16", "igcc16", "clang23"]
    for key, version in zip(labels, ["16.2.0", "16.2.0", "23.1.8"]):
        row = data["modes"][key]
        require(row["compiler"] == version and row["cache"] == row["pipe"] == "off", key)
    require(data["tools"]["Qt5Core"] == "5.15.15", "unexpected Qt")
    groups = []
    for step, count, eng, rus in [
            ("clean", 18, "Clean build", "Сборка с нуля"),
            ("local", 1, "One source file changed", "Правка одного исходника"),
            ("public", 16, "Shared header changed", "Правка общего заголовка")]:
        samples = [s for trial in data["trials"] if trial["step"] == step for s in trial["samples"]]
        require(all(s["objects"] == count for s in samples), step)
        times = [median(s["ms"] for s in samples if s["mode"] == label)/1000 for label in labels]
        detail = f"{count} из 18 объектов" if ru else f"{count} of 18 objects"
        groups.append((rus if ru else eng, detail, times))
    return chart("Qt 5.15   ·   GCC 16.2 / igcc 0.5 exp2 / Clang 23.1",
                 ("C++20   ·   Debug   ·   6 задач   ·   без PCH, unity и кеша   ·   Ryzen" if ru else
                  "C++20   ·   Debug   ·   6 jobs   ·   no PCH, unity or cache   ·   Ryzen"),
                 groups,
                 ("Медиана 4 сборок с линковкой. Для каждой правки своя шкала. Меньше — быстрее." if ru else
                  "Median of 4 builds including linking. Separate scale per task. Shorter is faster."), ru)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    o = parser.parse_args()
    data = json.loads((HERE/"results/debug-amd64.json").read_text())
    compare.verify(data)
    for lang in ("en", "ru"):
        path = HERE/"results"/f"debug-{lang}.svg"
        text = render(data, lang == "ru")
        if o.write:
            path.write_text(text)
        else:
            require(text == path.read_text(), f"regenerate {path.name}")
