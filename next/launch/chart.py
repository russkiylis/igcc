#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Display complete user-visible build intervals and aggregate edit timing without double-counting jobs."""
from argparse import ArgumentParser
from collections import Counter
from html import escape
import gzip
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
KEYS = ("plain", "default", "live")
LABELS = ("GCC 16.2", "ig++ exp2", "igcc-lab")
COLORS = ("#ffbd83", "#88cafa", "#7debb9")


def measures(row):
    cold = row["steps"][0]["ns"]
    edits = sum(s["ns"] for s in row["steps"][1:])
    return cold, edits, cold+edits+row["close_ns"]


def portions(row):
    # The logs are in integer milliseconds. Within each invocation every
    # millisecond is attributed once, including gaps and category overlap.
    totals = Counter()
    for s in row["steps"][1:]:
        totals.update(s["ninja"]["ms"])
    total = measures(row)[1]/1e9
    head = tuple(totals[key]/1000 for key in ("compile", "archive", "link", "other", "overlap"))
    residual = total-sum(head)
    if residual < -0.002*len(row["steps"]):
        raise ValueError("impossible elapsed time")
    return (*head, residual)


def summary(project):
    doc = json.loads(gzip.decompress((ROOT/"results"/("edits-"+project+".json.gz")).read_bytes()))
    values = {}
    for side in KEYS:
        rows = [r for r in doc["runs"] if r["side"] == side]
        if len(rows) != 3:
            raise ValueError("expected three complete sessions")
        values[side] = tuple(median(x)/1e9 for x in zip(*(measures(r) for r in rows)))
        print(project, side, "medians", *[round(v, 4) for v in values[side]])
        # Use the series with the median edit time so every component adds
        # up to that series. Independent component medians would not.
        middle = sorted(rows, key=lambda r:measures(r)[1])[1]
        print("compile, archive, link, other, mixed, rest", *[round(v, 4) for v in portions(middle)])
    for name, a in (("GCC", "plain"), ("ig++", "default")):
        print("ratios vs", name, [round(x/y, 3) for x, y in zip(values[a], values["live"])])
    return len(doc["edits"]), values


def draw(groups, ru):
    def tr(en, local):
        return local if ru else en

    def fmt(t):
        return f"{t:.2f}".replace(".", "," if ru else ".")

    title = tr("Building and editing with igcc-lab", "Сборка и правки с igcc-lab")
    caption = tr("Elapsed seconds including linking. Shorter is faster. Each group has its own scale.",
                 "Время в секундах с линковкой. Короче — быстрее. У каждой группы своя шкала.")
    ink, muted, green = "#f4f8fe", "#bad1df", COLORS[2]
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="740" viewBox="0 0 1120 740" '
             'role="img" aria-labelledby="heading description">',
             '<title id="heading">'+escape(title)+'</title>', "",
             '<rect x="0" y="0" width="1120" height="740" fill="#0b202b" rx="22"/>',
             '<g font-family="DejaVu Sans,Arial,sans-serif">']

    def label(x, y, s, size=18, color=ink, bold=False, anchor="start"):
        weight = 700 if bold else 400
        parts.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                     f'fill="{color}" text-anchor="{anchor}">{escape(s)}</text>')

    label(38, 54, title, 34, ink, True)
    label(38, 87, caption, 18, muted)
    alt = [caption]
    for index, (count, values) in enumerate(groups):
        y = 116+index*253
        parts.append(f'<path stroke="#31505d" d="M38 {y}h1044M656 {y+57}v173"/>')
        heading = [tr("Qt Creator  ·  sdktool  ·  25 objects", "Qt Creator  ·  sdktool  ·  25 объектных файлов"),
                   tr("Qt Quick  ·  64 QML components  ·  70 objects",
                      "Qt Quick  ·  64 компонента QML  ·  70 объектных файлов")][index]
        alt.append(heading)
        label(38, y+38, heading, 24, ink, True)
        for j, x in enumerate((221, 684)):
            what = tr("Clean build", "С нуля") if not j else tr(
                f"{count} rebuilds", f"{count} пересборок")
            top = max(z[j] for z in values.values())
            label(x, y+82, what, 20, ink, True)
            label(x+398, y+82, fmt(values["plain"][j]/values["live"][j])+"×", 24, green, True, "end")
            alt.append(what)
            for i, (key, name, color) in enumerate(zip(KEYS, LABELS, COLORS)):
                height = y+124+44*i
                if not j:
                    label(38, height, name, 20, color, i == 2)
                elapsed = values[key][j]
                alt.append(name+" "+fmt(elapsed))
                for width, fill in ((294, "#1d3847"), (294*elapsed/top, color)):
                    parts.append(f'<rect x="{x}" y="{height-17}" width="{width:.2f}" '
                                 f'height="20" fill="{fill}" rx="5"/>')
                label(x+398, height, fmt(elapsed), 20, color, i == 2, "end")
    parts[2] = '<desc id="description">'+escape(". ".join(alt))+'</desc>'
    parts.append('<path stroke="#31505d" d="M38 622h1044"/>')
    label(38, 655, tr("Medians of three sessions  ·  Speedups vs GCC 16.2  ·  No PCH, unity build or object cache",
                      "Медианы трёх сеансов  ·  Ускорение к GCC 16.2  ·  Без PCH, unity и кеша объектов"), 17, muted)
    label(38, 687, tr("The first build includes startup. Subsequent edits keep the same lab session open.",
                      "Сборка с нуля включает запуск. Между правками процесс igcc-lab остаётся в памяти."), 17, muted)
    label(38, 718, "Ryzen 5 3600   /   Debian 13 amd64   /   Qt 6.8.2   /   -O0 -g0   /   Ninja -j2   /   mold", 17, muted)
    return "\n".join([*parts, "</g></svg>"])+"\n"


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    values = [summary(name) for name in ("sdktool", "controls")]
    for lang in ("en", "ru"):
        path = ROOT/("results-"+lang+".svg")
        svg = draw(values, lang == "ru")
        if args.write:
            path.write_text(svg)
        elif path.read_text() != svg:
            raise ValueError("refresh "+path.name)
