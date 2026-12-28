#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare initial builds and subsequent edits. Quantify what is outside compiler child time."""
from argparse import ArgumentParser
import gzip
from html import escape
import json
from pathlib import Path
from statistics import median

from app import totals

HERE = Path(__file__).resolve().parent
ENGINES = ("plain", "release", "direct", "shared")


def summary(data):
    rows = data["rounds"]
    values = {k: tuple(median(z)/1e9 for z in zip(*(totals(r[k]) for r in rows))) for k in ENGINES}
    for k, (cold, edits, total) in values.items():
        print(k, f"cold {cold:.3f}, 16 edits {edits:.3f}, total {total:.3f}")
    phases = []
    for row in rows:
        events = [e["event"] for e in row["shared"]["edits"]]
        cc = sum(e["frontend_ns"] for e in events)
        assembler = sum(e["assemble_ns"] for e in events)
        setting = sum(e.get("promotion", {}).get("ns", 0)+e.get("leave_ns", 0) for e in events)
        other = totals(row["shared"])[1]-cc-assembler-setting
        if other < 0:
            raise ValueError("negative residual")
        phases.append((cc, assembler, setting, other))
    child, assembly, setup, rest = [median(z)/1e9 for z in zip(*phases)]
    print(f"edits: compiler {child:.3f}, assembler {assembly:.3f}, transitions {setup:.3f}, remaining {rest:.3f}")
    print(f"5x budget {values['plain'][1]/5:.3f}, left for compiler if other components stay fixed "
          f"{values['plain'][1]/5 - rest - setup - assembly:.3f} seconds")
    return values


def draw(values, ru):
    def fmt(seconds):
        return f"{seconds:.2f}".replace(".", "," if ru else ".")

    def tr(en, local):
        return local if ru else en

    title = tr("Editing Qt Creator’s sdktool", "Пересборка sdktool из Qt Creator")
    green, ink, muted = "#7debb9", "#f4f8fe", "#bccee0"
    caption = tr("Four files, four different edits each. Every edit rebuilt one object and relinked the program.",
                 "По четыре правки в четырёх файлах. После каждой пересобирался один объект и шла линковка.")
    labels = ["GCC 16.2", "igcc 0.5.0 exp2", tr("Trial, separate", "Опытный, раздельно"),
              tr("Trial, sharing", "Общий разбор")]
    colors = ["#a9bdd9", "#73c3ea", "#bdafea", green]
    unit = tr(" s", " с")
    alt = " · ".join(label+" "+fmt(values[k][0])+unit+" / "+fmt(values[k][1])+unit
                     for k, label in zip(ENGINES, labels))
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="492" viewBox="0 0 1080 492" role="img" aria-labelledby="title desc">',
           f'<title id="title">{escape(title)}</title><desc id="desc">{escape(caption+" "+alt)}</desc>',
           '<rect width="1080" height="492" fill="#0b202b" rx="20"/>',
           '<g font-family="DejaVu Sans,Arial,sans-serif">']

    def label(x, y, s, size=18, color=ink, weight=400, anchor="start"):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{color}" text-anchor="{anchor}">{escape(s)}</text>')

    label(36, 53, title, 32, ink, 700)
    label(36, 87, caption, 17, muted)
    top = max(x for v in values.values() for x in v[:2])
    for i, x in enumerate((268, 673)):
        label(x, 146, [tr("Clean build", "С нуля"), tr("16 rebuilds", "16 пересборок")][i], 21, ink, 700)
        label(x+365, 146, fmt(values["plain"][i]/values["shared"][i])+"×", 25, green, 700, "end")
        for k, y, name, color in zip(ENGINES, (195, 247, 299, 351), labels, colors):
            if not i:
                label(36, y, name, 18, color, 700 if k == "shared" else 400)
            w = 250*values[k][i]/top
            for length, fill in ((250, "#1d3847"), (w, color)):
                svg.append(f'<rect x="{x}" y="{y-18}" width="{length:.2f}" height="21" fill="{fill}" rx="4"/>')
            label(x+365, y, fmt(values[k][i])+unit, 20, color, 700, "end")
    svg.append('<path stroke="#304c5a" d="M36 108h1008M36 387h1008M651 124v242"/>')
    label(36, 425, tr("Median of four runs · speedups relative to GCC 16.2 · no PCH, unity or object cache",
                      "Медиана четырёх прогонов · ускорение к GCC 16.2 · без PCH, unity и кеша объектов"), 17, muted)
    label(36, 458, "Ryzen 5 3600   /   Debian 13   /   Qt 6.8.2   /   C++20   /   -O0 -g0   /   Ninja -j2   /   mold", 17, muted)
    return "\n".join([*svg, "</g></svg>"])+"\n"


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    write = parser.parse_args().write
    values = summary(json.loads(gzip.decompress((HERE/"results/app.json.gz").read_bytes())))
    for lang in ("en", "ru"):
        path = HERE/("edits-"+lang+".svg")
        expected = draw(values, lang == "ru")
        if write:
            path.write_text(expected)
        elif path.read_text() != expected:
            raise ValueError("refresh "+path.name)
