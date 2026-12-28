#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Plot the first real edit, average subsequent edit and total in an already-built CMake project."""
from argparse import ArgumentParser
from html import escape
from itertools import accumulate
from statistics import median

from verify_focus import HERE, RESULTS, audit, json, read, require, totals, verify

SIDES = ("plain", "default", "live")
NAMES = ("GCC 16.2", "ig++ exp2", "focus")
COLORS = ("#ffbd83", "#88cafa", "#7debb9")


def stats(profile):
    info = json.loads((audit.RESULTS/"identity.json").read_text())
    data = read(("debug-" if profile == "debug" else "")+"timing", info)
    verify(data, data["edits"], False, profile)
    values, cumulative = {}, {}
    for side in SIDES:
        rows = [r for r in data["runs"] if r["side"] == side]
        require(len(rows) == 3, "incomplete sessions")
        first, rest, whole = [median(col)/1e9 for col in zip(*(totals(r) for r in rows))]
        values[side] = [first, rest/11, whole]
        cumulative[side] = [median(t) for t in zip(*(list(accumulate(s["ns"] for s in r["steps"]))
                                                    for r in rows))]
        print(profile, side, *(round(n, 4) for n in values[side]))
    # At which prompt had the median elapsed time already paid for the new
    # process? Excludes exit only in the prompt-to-prompt comparison.
    for side in ("plain", "default"):
        indices = [i for i,(live, other) in enumerate(zip(cumulative["live"], cumulative[side])) if live >= other]
        crossover = max(indices, default=-1)+2
        print(profile, side, "first faster prompt from then on", crossover if crossover <= 12 else "none",
              "ratios", *[round(a/b, 3) for a,b in zip(values[side], values["live"])])
    return values


def draw(panels, ru):
    def tr(en, other):
        return other if ru else en

    def fmt(x, places=2):
        return f"{x:.{places}f}".replace(".", "," if ru else ".")

    main, grey, accent = "#f4f8fe", "#bad1df", COLORS[2]
    title = tr("Editing one C++ file in Qt Creator’s sdktool", "Правки одного файла C++ в sdktool из Qt Creator")
    note = tr("Elapsed seconds including linking. Each column has its own scale. Shorter is faster.",
              "Секунды с линковкой. В каждом столбце своя шкала. Короче — быстрее.")
    alt = [note]
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1160" height="690" viewBox="0 0 1160 690" '
           'role="img" aria-labelledby="title desc">',
           '<title id="title">'+escape(title)+'</title>', "",
           '<rect width="1160" height="690" fill="#0b202b" rx="22"/>',
           '<g font-family="DejaVu Sans,Arial,sans-serif">']

    def label(x,y,content,size=18,color=main,bold=False,end=False):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                   f'font-weight="{700 if bold else 400}" text-anchor="{"end" if end else "start"}">'
                   f'{escape(content)}</text>')

    label(35,50,title,31,main,True)
    label(35,83,note,18,grey)
    names = [tr("First edit", "Первая правка"), tr("Mean of next 11", "Среднее следующих 11"),
             tr("All 12 edits", "Все 12 правок")]
    for k, values in enumerate(panels):
        y = 108+235*k
        caption = ("-O0 -g0   ·   "+tr("No debug information", "Без отладочной информации"),
                   "-O0 -g   ·   "+tr("Debug build", "С отладочной информацией"))[k]
        label(35, y+35, caption, 22,main,True)
        alt.append(caption)
        label(1125, y+35, fmt(values["plain"][2]/values["live"][2])+"× "+tr("vs GCC in total", "к GCC за сеанс"),
              22, accent, True, True)
        svg.append(f'<path stroke="#31505d" d="M35 {y}h1090M495 {y+51}v164M820 {y+51}v164"/>')
        for j,x in enumerate((191,518,843)):
            greatest = max(a[j] for a in values.values())
            label(x,y+75,names[j],18,main,True)
            alt.append(names[j])
            for i,(side, pretty, color) in enumerate(zip(SIDES,NAMES,COLORS)):
                mid = y+111+41*i
                if not j:
                    label(35,mid,pretty,18,color,i == 2)
                v = values[side][j]
                for width,paint in ((194,"#1d3847"),(194*v/greatest,color)):
                    svg.append(f'<rect x="{x}" y="{mid-15}" width="{width:.2f}" height="18" rx="5" fill="{paint}"/>')
                label(x+279,mid,fmt(v,3 if j == 1 else 2),18,color,i == 2,True)
                alt.append(pretty+" "+fmt(v,3))
    svg[2] = '<desc id="desc">'+escape(". ".join(alt))+'</desc>'
    svg.append('<path stroke="#31505d" d="M35 578h1090"/>')
    label(35,610,tr("The first edit includes startup and parsing. The total includes shutdown. Three sessions per variant.",
                    "Первая правка включает запуск и разбор. Полное время включает выход. По три сеанса на вариант."),16,grey)
    label(35,640,tr("Already built before the edits. No PCH, unity build or object cache. Medians across sessions.",
                    "Проект заранее собран. Без PCH, unity и кеша объектов. На графике медианы по сеансам."),16,grey)
    label(35,670,"Qt Creator 16.0.1   /   main.cpp   /   Qt 6.8.2   /   Ryzen 5 3600   /   Debian 13 amd64   /   Ninja -j2   /   mold",16,grey)
    return "\n".join([*svg, "</g></svg>"])+"\n"


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    panels = [stats(p) for p in ("lean", "debug")]
    for lang in ("en", "ru"):
        path = HERE/("focus-"+lang+".svg")
        svg = draw(panels, lang == "ru")
        if args.write:
            path.write_text(svg)
        require(svg == path.read_text(), "edit chart differs")
