#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Render only the measured compile + archive + link times, including misses."""
from argparse import ArgumentParser
from html import escape
from statistics import median

import linked
import verify_regions as vr
from store import digest, need

ROOT = vr.HERE
OUT = ROOT / "linked"
DATA = OUT / "results" / "amd-linked.json"
SOURCES = {"linked.py", "trial.py", "store.py", "direct.py", "generate.py", "regions.inc", "lookups.inc"}
CASES = (
    ("First build", "Первая сборка", (0,)),
    ("New header value", "Новая правка заголовка", (1, 2, 3)),
    ("Revert header", "Откат заголовка", (4,)),
    ("New method body", "Новая правка метода", (5, 6)),
    ("Restore earlier body", "Возврат версии метода", (7,)),
)


def read():
    archive = vr.load(DATA)
    direct, recheck = (vr.load(ROOT / "results" / ("amd-" + s + ".json"))
                       for s in ("direct", "recheck"))
    vr.verify([direct, recheck])
    need(archive["schema"] == 1 and archive["direct"] is True and direct["direct"] is True
         and not recheck["direct"] and archive["images"] == direct["images"]
         and direct["cwd"] == recheck["cwd"], "wrong experiment or compiler")
    need(archive["scripts"] == {f: digest((ROOT / f).read_bytes()) for f in SOURCES}
         and archive["link"] == list(linked.LINK)
         and archive["main"]["source"] == digest(linked.MAIN), "wrong link recipe")
    rows = archive["rows"]
    linked.validate(rows)
    source = [r["source"] for r in rows]
    need(len(set(source)) == 3 and len(set(source[:5])) == 1 and source[5] == source[7],
         "unexpected input versions")
    for r in rows:
        for k in ("archive", "binary"):
            need(vr.SHA.fullmatch(r["base"][k]), "invalid digest")
        for u in r["base"]["units"]:
            need(vr.SHA.fullmatch(u["obj"]) and vr.SHA.fullmatch(u["deps"]), "invalid unit")
    return [tuple(median(rows[i][s]["ns"]["primary"] for i in indices) / 1e9
                  for s in linked.SIDES) for _, _, indices in CASES]


def render(results, ru):
    title = "Четыре файла Qt и линковка" if ru else "Four Qt files and a relink"
    caption = ("Секунды от запуска компиляции до готовой программы" if ru
               else "Seconds from compiler launch to linked executable")
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 603" '
           'width="960" height="603" role="img" aria-labelledby="title desc">',
           f'<title id="title">{title}</title>', f'<desc id="desc">{caption}</desc>',
           '<rect width="960" height="603" rx="16" fill="#112438"/>',
           '<g font-family="DejaVu Sans, Arial, sans-serif" fill="#f3f7f9">']

    def label(x, y, value, size=17, color="#f3f7f9", weight=400, anchor="start"):
        out.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
                   f'font-weight="{weight}" fill="{color}">{escape(value)}</text>')

    def rect(x, y, width, height, color):
        out.append(f'<rect x="{x}" y="{y}" width="{width:.2f}" height="{height}" '
                   f'rx="3" fill="{color}"/>')

    def number(x):
        v = f"{x:.3f}"
        return v.replace(".", ",") if ru else v

    label(32, 47, title, 28, weight=700)
    label(928, 45, "Ryzen  ·  Debian  ·  x86-64", 16, "#b4c8d8", anchor="end")
    label(32, 80, caption, 17, "#b4c8d8")
    colors = ("#9cc6ef", "#68dfc3")
    for x, color, name in zip((32, 334), colors, ("ig++ exp2", "Кеш на диске" if ru else "Disk cache")):
        rect(x, 103, 18, 13, color)
        label(x + 28, 116, name, 16)
    label(928, 116, "Меньше — лучше" if ru else "Lower is better", 16, "#b4c8d8", anchor="end")
    limit = max(max(pair) for pair in results)
    for i, (case, times) in enumerate(zip(CASES, results, strict=True)):
        y = 135 + i * 79
        rect(32, y, 896, 1, "#30445b")
        label(32, y + 35, case[int(ru)], 18, weight=600)
        count = len(case[2])
        label(32, y + 58, ("1 замер" if ru else "1 sample") if count == 1 else
              (f"Медиана из {count}" if ru else f"Median of {count}"), 14, "#a9bed0")
        for j, (sec, color) in enumerate(zip(times, colors, strict=True)):
            bar = sec / limit * 498
            rect(334, y + 16 + j * 26, bar, 17, color)
            label(928, y + 31 + j * 26, number(sec), 18, color, 600, "end")
    rect(32, 530, 896, 1, "#30445b")
    label(32, 558, "В тесте новую настройку из заголовка читает один файл из четырёх." if ru else
          "The test deliberately makes only one of the four files use the new header value.", 16)
    label(32, 582, "Обе новые правки метода потребовали полной компиляции файла." if ru else
          "Both new method edits required compiling the changed file in full.", 16, "#b4c8d8")
    return "\n".join(out + ["</g>", "</svg>", ""])


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    times = read()
    for lang in ("en", "ru"):
        path = OUT / ("times-" + lang + ".svg")
        result = render(times, lang == "ru")
        if args.check:
            need(path.read_text(encoding="utf-8") == result, "stale chart")
        else:
            path.write_text(result, encoding="utf-8")
    for (title, _, _), (base, trial) in zip(CASES, times, strict=True):
        print(title, f"{base:.3f} / {trial:.3f} s", f"{base / trial:.2f}x")
