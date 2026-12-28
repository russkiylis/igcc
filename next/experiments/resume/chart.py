#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Render the full-build measurements for one compiler, with and without a checkpoint."""
from argparse import ArgumentParser
from statistics import median
import sys

from verify import HERE, RESULTS, ROOT, load, require, verify_build

sys.path.insert(0, str(ROOT/"tools"))
from igcc_bars import chart


def render(data, ru):
    rows, n = data["steps"], data["rounds"]
    groups = []
    for sample, en, title, detail, caption in (
        (rows[:1], "Initial build", "Первая сборка", "1 run", "1 запуск"),
        (rows[2:2+n], "Edit one .cpp", "Правка одного .cpp", f"Median of {n} edits", f"Медиана {n} правок"),
        (rows[2+n:3+n], "Private header", "Правка заголовка", "1 new session", "1 новый сеанс"),
    ):
        values = [median(s[k]["ns"] for s in sample) / 1e9 for k in ("direct", "resume")]
        groups.append((title if ru else en, caption if ru else detail, values))
    return chart(
        "Qt 5 + Eigen   ·   CMake + Ninja   ·   igcc / GCC 16.2",
        "Один компилятор   ·   2 задачи   ·   с линковкой   ·   без PCH, unity и кеша объектов" if ru else
        "Same compiler   ·   2 jobs   ·   includes linking   ·   no PCH, unity or object cache",
        groups, "Опыт с сохранением состояния одного .cpp. Для каждой задачи своя шкала. Меньше — быстрее." if ru else
        "Experimental live state for one .cpp. Separate scale per task. Shorter is faster.",
        ru, labels=("Обычно", "Опыт") if ru else ("Direct", "Resume"),
        comparison="Время" if ru else "Time")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    data = load(RESULTS/"cmake.json.gz")
    verify_build(data)
    for lang in ("en", "ru"):
        path = HERE/f"cmake-{lang}.svg"
        image = render(data, lang == "ru")
        if args.write:
            path.write_text(image)
        else:
            require(path.read_text() == image, f"regenerate {path.name}")
