#!/usr/bin/env python3
"""Regenerate Markdown timing rows for the release, using the same units as the HTML."""
from pathlib import Path
import json
from statistics import geometric_mean, median

from report import duration, num, trial

ROOT = Path(__file__).resolve().parents[1]
VERSION = (ROOT / "VERSION").read_text().strip()
DATA = ROOT / "docs/results" / VERSION


def samples(*names):
    for name in names:
        for item in json.loads((DATA / (name + ".json")).read_text())["trials"]:
            trial(item)  # recompute the median and check result hashes first
            yield item, item["median_ms"]


def delta(candidate, baseline):
    percent = 100 * (candidate / baseline - 1)
    return ("−" if percent < 0 else "+") + num(abs(percent)) + "%"


def row(name, times, *suffixes):
    return "| " + " | ".join([name, *map(duration, times), *suffixes]) + " |"


def project_rows(*groups):
    names = {"rebuild ninja-build": "Ninja", "rebuild zlib": "zlib", "rebuild fmtlib": "fmt"}
    for item, times in samples(*groups):
        name = item["config"] + ", " + names[item["name"]]
        gcc, tuned, pipe, cold, warm = (times[k] for k in
                                       ("Debian", "igcc-compiler", "igcc-core", "igcc-empty", "igcc-warm"))
        yield row(name, [gcc, tuned, pipe, cold, warm], delta(cold, gcc), num(gcc / warm) + "×")


def projects():
    yield from project_rows("projects", "projects-release", "projects-debug")


def sensitivity():
    """Keep all three primary series fixed. Never select the faster replicate."""
    rows = list(samples("projects", "projects-release", "projects-debug"))
    groups = sorted({d["name"] for d, _ in rows})
    if len(groups) != 3 or any(sum(d["name"] == g for d, _ in rows) != 3 for g in groups):
        raise ValueError("Expected three projects and three build types")

    def pct(value):
        return ("−" if value < 1 else "+") + num(abs(value - 1) * 100, 2) + "%"

    modes = (("igcc-compiler", "Только GCC"), ("igcc-core", "Авто -pipe"),
             ("igcc-empty", "Кеш пуст"))
    for key, label in modes:
        def estimate(omit=None):
            return geometric_mean(t[key] / t["Debian"] for d, t in rows if d["name"] != omit)

        paired = geometric_mean(median(b / a for a, b in zip(d["ms"]["Debian"], d["ms"][key],
                                                               strict=True)) for d, _ in rows)
        omitted = [estimate(g) for g in groups]
        yield (f"| {label} | {pct(estimate())} | {pct(paired)} | "
               f"{pct(min(omitted))} … {pct(max(omitted))} |")


def repeat():
    yield from project_rows("release-repeat")


def iteration():
    names = {"empty": "Все файлы, кеш пуст", "edit": "Изменён `build.cc`",
             "header": "Изменён `graph.h`", "warm": "Объекты удалены, кеш сохранён"}
    for item, times in samples("iteration"):
        gcc, mold, tools, igcc, no_pipe = (times[k] for k in
                                            ("gcc", "gcc-mold", "gcc-tools", "igcc", "igcc-no-pipe"))
        yield row(names[item["name"]], [gcc, mold, tools, igcc, no_pipe],
                  delta(igcc, gcc), delta(igcc, mold), delta(igcc, tools))


def fixed_linker():
    (_, times), = samples("comparison-mold")
    for linker, baseline, candidate in (("Системный", "GCC", "igcc-compiler"),
                                        ("mold", "gcc-mold", "igcc-compiler-mold")):
        gcc, igcc = times[baseline], times[candidate]
        yield row(linker, [gcc, igcc], delta(igcc, gcc))


def files():
    names = {"compile zlib": "zlib, deflate.c, `-O2`", "compile ninja": "Ninja, build.cc, `-O0 -g`",
             "compile fmt": "fmt, format.cc, `-O2`", "Eigen debug": "Eigen, `-O0 -g`",
             "Eigen release": "Eigen, `-O2`", "QCustomPlot RelWithDebInfo": "Qt, qcustomplot.cpp, `-O2 -g`"}
    for item, times in samples("installed", "eigen", "qcustomplot"):
        ref = "Debian" if "Debian" in times else "GCC"
        rss = item.get("median_peak_kib", {})
        memory = " → ".join(num(rss[k] / 1024, 0) for k in (ref, "igcc")) if rss else "—"
        yield row(names[item["name"]], [times[ref], times["igcc"]], delta(times["igcc"], times[ref]), memory)


def oneshot():
    for item, times in samples("oneshot"):
        alt = "igcc-no-pipe" if item["name"] == "Debug" else "igcc -pipe"
        yield row(item["name"], [times[k] for k in ("GCC", "GCC -pipe", "igcc", alt)],
                  delta(times["igcc"], times["GCC"]))


def cli():
    names = {"version": "Запрос версии", "tiny C compile": "Компиляция минимального C",
             "tiny C compile + link": "Та же программа с линковкой"}
    for item, times in samples("cli"):
        yield row(names[item["name"]], [times["gcc"], times["igcc"]], delta(times["igcc"], times["gcc"]))


def lto():
    for item, times in samples("lto-ninja-build", "lto-zlib"):
        name = item["name"].split()[0] + ", " + str(item["objects"]) + " .o"
        yield row(name, [times[k] for k in ("Debian", "igcc", "mold", "Clang-host",
                                             "LTO-PGO", "LTO-PGO+BOLT")])


TABLES = {"BENCHMARKS.md": (projects, sensitivity, repeat, iteration, fixed_linker, files, oneshot, cli),
          "RESEARCH.md": (lto,)}


if __name__ == "__main__":
    for path, functions in TABLES.items():
        for function in functions:
            print(path, function.__name__)
            print(*function(), sep="\n")
            print()
