#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draw the measured sdktool application, with its two separate system controls."""
from argparse import ArgumentParser
from html import escape
import json
from pathlib import Path
from statistics import median

from verify_lab import load, need

HERE = Path(__file__).resolve().parent


def values():
    result = {}
    for name in ("app", "additional"):
        doc = json.loads(load(name))
        for k in doc["variants"]:
            result[k] = median(r[k]["ns"] for r in doc["pairs"])/1e9
    return result


def draw(data, ru):
    fg, dim, green = "#f0f7fb", "#bad1d6", "#79edbe"

    def fmt(num, digits=2):
        text = format(num, f".{digits}f")
        return text.replace(".", ",") if ru else text

    title = "Чистая сборка sdktool" if ru else "Clean build of sdktool"
    sub = "Qt Creator 16.0.1  ·  25 объектов и линковка  ·  2 потока" if ru else (
        "Qt Creator 16.0.1  ·  25 objects and link  ·  2 jobs")
    legend = [
        ("plain", "GCC 16.2", "#94b8db"),
        ("release", "igcc 0.5.0 exp2", "#7fd3ec"),
        ("direct", "Опытный, раздельно" if ru else "Trial, separate", "#a6b6d3"),
        ("shared", "Общие заголовки" if ru else "Trial, sharing", green),
        ("gcc14", "GCC 14.2", "#94b8db"),
        ("clang19", "Clang 19", "#f6c379"),
    ]
    unit = " с" if ru else " s"
    desc = " · ".join(label+" "+fmt(data[name])+unit for name, label, _ in legend)
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="616" viewBox="0 0 1000 616" role="img" aria-labelledby="title desc">',
           f'<title id="title">{title}</title><desc id="desc">{desc}</desc>',
           '<defs><linearGradient id="bg" x2="1" y2=".6"><stop stop-color="#0c1c26"/><stop offset="1" stop-color="#0b2528"/></linearGradient></defs>',
           '<rect width="1000" height="616" fill="url(#bg)" rx="20"/>',
           '<g font-family="DejaVu Sans, Arial, sans-serif">']

    def txt(x, y, text, size=18, color=fg, w=400, anchor="start"):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{w}" text-anchor="{anchor}">{escape(text)}</text>')

    txt(36, 50, title, 31, fg, 700)
    txt(36, 83, sub, 18, dim)
    txt(962, 52, fmt(data["plain"]/data["shared"])+"×", 34, green, 700, "end")
    txt(962, 83, "к GCC 16.2" if ru else "vs GCC 16.2", 17, dim, 400, "end")
    txt(36, 136, "На базе GCC 16.2 · по четыре прогона" if ru else
        "Same GCC 16.2 base, four runs per configuration", 20, fg, 700)
    txt(36, 402, "Дополнительно · по два прогона" if ru else "Separate controls · two runs each", 20, fg, 700)
    top = max(data.values())
    for y, (k, label, color) in zip((184, 234, 284, 334, 450, 500), legend):
        txt(36, y, label, 18, green if k == "shared" else fg, 700 if k == "shared" else 400)
        out.append(f'<rect x="292" y="{y-18}" width="530" height="20" fill="#213e46" rx="5"/>')
        length = 530*data[k]/top
        out.append(f'<rect x="292" y="{y-18}" width="{length:.2f}" height="20" fill="{color}" rx="5"/>')
        txt(962, y, fmt(data[k])+unit, 21, color, 700, "end")
    out.append('<path stroke="#35545d" d="M36 106h928M36 365h928M36 532h928"/>')
    txt(36, 564, "Медианы · Ryzen 5 3600 · Qt 6.8.2 · C++20 · -O0 -g0 · Ninja · mold" if ru else
        "Medians · Ryzen 5 3600 · Qt 6.8.2 · C++20 · -O0 -g0 · Ninja · mold", 17, dim)
    txt(36, 592, "Без PCH, unity и кеша объектов. Общие заголовки использованы для 17 файлов." if ru else
        "No PCH, unity or object cache. The trial shared parsed headers across 17 sources.", 17, dim)
    out.append("</g></svg>")
    return "\n".join(out)+"\n"


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    for lang in ("en", "ru"):
        p = HERE/("sdktool-"+lang+".svg")
        svg = draw(values(), lang == "ru")
        if args.write:
            p.write_text(svg)
        else:
            need(p.read_text() == svg, "regenerate the chart")
