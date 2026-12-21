#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Regenerate the English and Russian Qt charts from the measured build summaries."""
from argparse import ArgumentParser
import json
from pathlib import Path
import sys

import qt_build
import qt_scope
from statistics import median

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE.parent/"tools"))
from igcc_bars import chart, require
import edits


def data(folder):
    names = [d for d in edits.ALL if (folder/f"real-{d}-summary.json").is_file()]
    paths = [folder/f"real-{d}-summary.json" for d in names]
    qt_build.compare(paths)
    records = [json.loads(p.read_text()) for p in paths]
    first = records[0]
    core = first["target"] == "Core"
    planned = 8697 if core else 8691
    require(first["jobs"] == (4 if core else 10) and first["plan"]["commands"] == planned and
            first["plan"]["optimization"] == {"-Og": planned - 5, "-O0": 4, "-O3": 1}, "workload")
    require(first["timing"]["object_count"] == (358 if core else planned), "object count")
    clean = [d["timing"]["seconds"] for d in records]
    changes = []
    if (folder/"edits.json").is_file():
        text = json.loads((folder/"edits.json").read_text())
        require(not core and text["target"] == "all" and text["project"] == "real"
                and text["rounds"] == 4 and "pairs" in text, "edits")
        summary = edits.verify(text)
        for key in ("cpp", "qml", "header"):
            changes.append([summary[key][d+"_ms"]/1000 for d in edits.GNU])
        print("new edits", summary["new_edits"])
    scope = folder/"scope.json"
    if scope.is_file():
        require(names == list(edits.ALL) and changes, "scope trial requires all three builds")
        groups = qt_scope.summarize(json.loads(scope.read_bytes())["blocks"], edits.ALL)
        changes = [[median(groups["all", driver, key])/1000 for driver in names] for key in qt_scope.STEPS]
    return core, clean, changes


def render(core, clean, changes, ru):
    if core:
        title = "QtCore 6.8.2   ·   Intel Core i3 M 380"
        heading = "Сборка QtCore" if ru else "QtCore build"
        detail = "358 объектов" if ru else "358 objects"
    else:
        title = "Qt 6.8.2   ·   AMD Ryzen 5 3600"
        heading = "Сборка с нуля" if ru else "Clean build"
        detail = "8 691 объект" if ru else "8,691 objects"
    subtitle = f"GCC 16.2 / igcc 0.5 exp{1 if core else 2}{' / Clang 23.1' if len(clean) == 3 else ''}   ·   " \
               f"Debug   ·   mold 3.0   ·   Ninja -j{4 if core else 10}"
    groups = [(heading, detail, clean)]
    for (en, local), elapsed in zip((("C++ edit", "Правка C++"), ("QML edit", "Правка QML"),
                                     ("Shared header edit", "Правка заголовка")), changes):
        trials = 12 if len(elapsed) == 3 else 4
        groups.append((local if ru else en, f"Медиана {trials} прогонов" if ru else
                       f"Median of {trials} runs", elapsed))
    if changes:
        note = ("Одна чистая сборка. Без PCH, Unity и кеша. У каждой группы своя шкала." if ru else
                "One clean build per compiler. No PCH, unity or cache. Separate elapsed-time scales.")
    else:
        note = ("Один прогон без PCH, Unity и кеша. Qt выбирает разные флаги для Clang и GCC." if ru else
                "One run each. PCH, unity and cache off. Qt selects different flags for Clang and GCC.")
        if len(clean) == 2:
            note = ("Один прогон без PCH, Unity и кеша." if ru else "One run each, no PCH, unity or cache.")
    return chart(title, subtitle, groups, note, ru)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--write", action="store_true")
    opts = parser.parse_args()
    sample = data(opts.folder)
    for locale in ("en", "ru"):
        name = opts.folder/f"qt-{locale}.svg"
        svg = render(*sample, locale == "ru")
        if opts.write:
            name.write_text(svg)
        else:
            require(svg == name.read_text(), f"stale chart {name}")
