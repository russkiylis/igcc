#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from argparse import ArgumentParser
import sys
from verify_nested import HERE, require, times, verify

sys.path.insert(0, str(HERE.parents[2]/"tools"))
from igcc_bars import chart


def render(data, ru):
    names = ["Утилита sdktool целиком", "Только объекты sdktool", "Библиотека Utils", "Библиотека C++"] if ru else [
        "Complete sdktool build", "sdktool objects only", "Utils library sample", "C++ library sample"]
    detail = ["25 объектов и линковка, -j2", "17 объектов, -j1", "8 объектов, -j1", "8 объектов, -j1"] if ru else [
        "25 objects and link, -j2", "17 objects, -j1", "8 objects, -j1", "8 objects, -j1"]
    rows = [(a, b, times(data[key])) for a, b, key in zip(names, detail, ("cmake", "sdk", "utils", "cpp"))]
    return chart(
        "Qt Creator 16.0.1 · Вложенные заголовки" if ru else "Qt Creator 16.0.1 · Nested headers",
        "GCC 16.2 · четыре пары · время в секундах · без PCH и кеша объектов"
        if ru else "GCC 16.2 · four pairs · elapsed seconds · no PCH or object cache",
        rows, "Каждая пара — отдельный опыт. Во всех учтён запуск компилятора. Меньше — лучше."
        if ru else "Separate experiments. All times include compiler startup. Shorter is faster.", ru,
        common_scale=True, labels=["Обычно", "Вместе"] if ru else ["Direct", "Shared"],
        comparison="разница" if ru else "change")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    docs = verify()
    for lang in ("en", "ru"):
        path = HERE/f"build-{lang}.svg"
        image = render(docs, lang == "ru")
        if args.write:
            path.write_text(image)
        else:
            require(path.read_text() == image, f"regenerate {path.name}")
