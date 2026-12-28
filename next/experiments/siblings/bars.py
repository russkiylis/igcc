#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draw measured complete builds on a single zero-based time scale."""
from argparse import ArgumentParser
import sys

from verify_family import BUILDS, HERE, RESULTS, require, times, verify
from verify_creator import verify as check_creator
sys.path.insert(0, str(HERE.parents[2]/"tools"))
from igcc_bars import chart


def render(results, ru):
    rows = []
    for name, (n, k) in BUILDS.items():
        label = f"{n} исходников и moc" if ru else f"{n} sources and moc"
        detail = f"в группе {k} из {n-1}" if ru else f"{k} of {n-1} eligible"
        rows.append((label, detail, times(results[name])))
    return chart(
        "Чистая сборка Qt 5 и Eigen" if ru else "Clean Qt 5 and Eigen build",
        "CMake и Ninja, два потока · 4 пары · без PCH и кеша объектов"
        if ru else "CMake and Ninja, two jobs · 4 pairs · no PCH or object cache",
        rows,
        "Время включает запуск, разбор заголовков, компиляцию и линковку. Меньше — лучше."
        if ru else "Includes startup, header parsing, compilation and linking. Shorter is faster.",
        ru, common_scale=True, labels=["Обычно", "Вместе"] if ru else ["Direct", "Shared"],
        comparison="разница" if ru else "change")


def real(results, ru):
    labels = (("Плагин Lua", "14 объектов, 2 пары"), ("Лексер C++", "3 объекта, 4 пары")) if ru else (
        ("Lua plugin", "14 objects, 2 pairs"), ("C++ lexer", "3 objects, 4 pairs"))
    rows = [(name, detail, times(results[tag])) for (name, detail), tag in zip(labels, ("lua", "lexer"))]
    return chart(
        "Qt Creator 16.0.1" if not ru else "Файлы из Qt Creator 16.0.1",
        "Время компиляции с нуля · по одному файлу · без PCH и кеша объектов"
        if ru else "Cold object builds · one file at a time · no PCH or object cache",
        rows, "В каждой паре свой масштаб. Время включает разбор первого заголовка. Без линковки."
        if ru else "Separate scales. Includes first header parse. Excludes linking.", ru,
        labels=["Обычно", "Вместе"] if ru else ["Direct", "Shared"],
        comparison="разница" if ru else "change")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    results = verify(RESULTS)
    samples = check_creator()
    for lang in ("en", "ru"):
        for prefix, image in (("clean", render(results, lang == "ru")), ("creator", real(samples, lang == "ru"))):
            path = HERE/f"{prefix}-{lang}.svg"
            if args.write:
                path.write_text(image)
            else:
                require(path.read_text() == image, f"regenerate {path.name}")
