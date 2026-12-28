#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare full Qt module build times at two optimization levels."""
from argparse import ArgumentParser
import json
from statistics import median

from audit import HERE, app, read


def draw(ru):
    times = []
    for name in ("app", "optimized"):
        rows = json.loads(read(name))["rounds"]
        times.append({k: median(r[k]["ns"] for r in rows)/1e9 for k in app.ACTIVE})
    mx = max(max(t.values()) for t in times)
    fg, gray, mint = "#f4f8fe", "#bccee0", "#7debb9"

    def fmt(s):
        return f"{s:.2f}".replace(".", "," if ru else ".")

    def tr(en, local):
        return local if ru else en

    def label(x, y, msg, size=18, color=fg, weight=400, align="start"):
        svg.append(f'<text font-size="{size}" font-weight="{weight}" text-anchor="{align}" '
                   f'x="{x}" y="{y}" fill="{color}">{msg}</text>')

    title = tr("64 Qt Quick controls", "64 компонента Qt Quick")
    unit = tr(" s", " с")
    legend = ["GCC 16.2", "igcc 0.5.0 exp2", tr("Trial, separate", "Опытный, раздельно"),
              tr("Trial, sharing", "Общий разбор")]
    alt = " · ".join(s+" "+fmt(times[0][k])+unit+" / "+fmt(times[1][k])+unit for s, k in zip(legend, app.ACTIVE))
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="508" viewBox="0 0 1080 508" role="img" aria-labelledby="t d">',
           f'<title id="t">{title}</title><desc id="d">{alt}</desc>',
           '<rect width="1080" height="508" fill="#0b202b" rx="20"/>',
           '<g font-family="DejaVu Sans,Arial,sans-serif">']
    label(36, 52, title, 32, fg, 700)
    label(36, 86, tr("Clean build, including qmlcachegen, 70 C++ objects and linking",
                     "Чистая сборка с генерацией кода, компиляцией 70 файлов C++ и линковкой"), 18, gray)
    for i, x in enumerate((268, 673)):
        label(x, 143, ("-O0 -g0", "-O3 -g0")[i], 22, fg, 700)
        label(x, 171, (tr("Median of four runs", "Медиана четырёх запусков"),
                       tr("One run per compiler", "По одному запуску"))[i], 16, gray)
        t = times[i]
        label(x+365, 143, fmt(t["plain"]/t["shared"])+"×", 26, mint, 700, "end")
        for k, y, name, color in zip(app.ACTIVE, (217, 268, 319, 370), legend,
                                      ("#a9bdd9", "#73c3ea", "#bdafea", mint)):
            if not i:
                label(36, y, name, 18, color, 700 if k == "shared" else 400)
            for bar, fill in ((250, "#1d3847"), (250*t[k]/mx, color)):
                svg.append(f'<rect x="{x}" y="{y-18}" width="{bar:.2f}" height="21" rx="4" fill="{fill}"/>')
            label(x+365, y, fmt(t[k])+unit, 20, color, 700, "end")
    svg.append('<path stroke="#304c5a" d="M36 105h1008M36 401h1008M651 124v260"/>')
    label(36, 441, tr("Speedups vs GCC 16.2 · no PCH, unity or object cache · Qt Quick Controls Basic only",
                      "Ускорение к GCC 16.2 · без PCH, unity и кеша объектов · только Qt Quick Controls Basic"), 17, gray)
    label(36, 475, "Ryzen 5 3600   /   Debian 13   /   Qt 6.8.2   /   C++17   /   Ninja -j2   /   mold", 17, gray)
    return "\n".join([*svg, "</g></svg>"])+"\n"


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    for lang in ("en", "ru"):
        p = HERE/("controls-"+lang+".svg")
        svg = draw(lang == "ru")
        if args.write:
            p.write_text(svg)
        elif p.read_text() != svg:
            raise ValueError("stale chart")
