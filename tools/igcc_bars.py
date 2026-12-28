#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draw local build time bars from igcc-pilot schema 2 share.json. Python 3.9+, no network."""
import argparse
from html import escape
import json
import math
from pathlib import Path
from statistics import median
from tempfile import NamedTemporaryFile

PALETTE = (("GCC", "#94b8db"), ("igcc", "#79edbe"), ("Clang", "#f6c379"))
KINDS = {
    "local": ("One source file", "Один исходник"),
    "spread": ("Several source files", "Несколько исходников"),
    "header": ("Header", "Заголовок"),
    "private": ("Private header", "Приватный заголовок"),
    "public": ("Public header", "Публичный заголовок"),
    "other": ("Other changes", "Другие правки"),
}
MARKER = "<!-- igcc-bars 1 -->"


def require(value, message):
    if not value:
        raise ValueError(message)


def duration(s, ru=False):
    ms = round(s*1000)
    if ms >= 3600000:
        hours, rest = divmod(ms, 3600000)
        minutes, rest = divmod(rest, 60000)
        seconds = f"{rest/1000:06.3f}" if rest % 1000 else f"{rest//1000:02d}"
        value = f"{hours}:{minutes:02d}:{seconds}"
    elif ms >= 60000:
        minutes, rest = divmod(ms, 60000)
        value = f"{minutes}:{rest/1000:06.3f}"
    else:
        value = f"{s:.3f}" + (" с" if ru else " s")
    return value.replace(".", ",") if ru else value


def difference(values, ru=False, *, prefix=None):
    """Compare elapsed time, even when a third compiler sets the length of the scale."""
    percent = round(100 * (values[1] / values[0] - 1), 1)
    amount = f"{abs(percent):.1f}"
    if ru:
        amount = amount.replace(".", ",")
    sign = "−" if percent < 0 else "+" if percent > 0 else ""
    if prefix is None:
        prefix = "igcc к GCC" if ru else "igcc vs GCC"
    return prefix + "  " + sign + amount + "%"


def chart(title, subtitle, groups, note, ru=False, *, common_scale=False, labels=None, comparison=None):
    """Zero-based linear scales. Share one scale across groups only for comparable quantities."""
    require(0 < len(groups) <= 12, "Expected 1 to 12 groups")
    if labels is not None:
        require(len(labels) <= len(PALETTE) and all(len(values) == len(labels) for _, _, values in groups),
                "Expected a label per series")
        require(all(isinstance(label, str) and label for label in labels) and comparison, "Name the comparison")
    elements = []
    description = [subtitle]
    def label(x, y, text, size, color="#ecf4f9", bold=False, end=False):
        attrs = (' font-weight="700"' if bold else '') + (' text-anchor="end"' if end else '')
        elements.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}"{attrs}>{escape(text)}</text>')

    label(34, 46, title, 28, bold=True)
    label(34, 79, subtitle, 18, "#b5cfd3")
    y = 103
    for _, _, values in groups:
        require(len(values) in (2, 3) and all(type(v) in (int, float) and 0 < v < 1e9 and math.isfinite(v)
                                               for v in values), "Invalid build time")
    common = max(max(values) for _, _, values in groups) if common_scale else None
    for heading, detail, values in groups:
        elements.append(f'<path stroke="#335155" d="M34 {y}h932"/>')
        label(34, y+35, heading, 22, bold=True)
        detail = (detail + "   ·   " if detail else "") + difference(values, ru, prefix=comparison)
        label(966, y+35, detail, 18, "#b5cfd3", end=True)
        description.append(heading + " " + detail)
        y += 71
        for i, ((name, color), elapsed) in enumerate(zip(PALETTE, values)):
            if labels is not None:
                name = labels[i]
            length = 648*elapsed/(common or max(values))
            value = duration(elapsed, ru)
            description.append(name + " " + value)
            label(34, y+7, name, 20, color, bold=True)
            elements.append(f'<rect x="146" y="{y-10}" width="648" height="20" rx="4" fill="#24414a"/>')
            elements.append(f'<rect x="146" y="{y-10}" width="{length:.4f}" height="20" rx="4" fill="{color}"/>')
            label(966, y+7, value, 21, color, bold=True, end=True)
            y += 38
        y += 2
    label(34, y+20, note, 17, "#b5cfd3")
    h = y + 45
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="{h}" viewBox="0 0 1000 {h}" '
        'role="img" aria-labelledby="t d">',
        MARKER, f"<title id=\"t\">{escape(title)}</title>",
        f"<desc id=\"d\">{escape('. '.join(description + [note]))}</desc>",
        '<defs><linearGradient id="bg" x2="1" y2=".6"><stop stop-color="#0c1c26"/>'
        '<stop offset="1" stop-color="#0b2528"/></linearGradient></defs>',
        f'<rect width="1000" height="{h}" fill="url(#bg)" rx="18"/>',
        '<g font-family="DejaVu Sans, Arial, sans-serif">', *elements, '</g>', '</svg>', '',
    ])


def pilot(data, ru=False):
    require(data["schema"] == 2 and data["pch"] == "disabled", "Use igcc-pilot share.json with schema 2")
    require(data["config"] in ("Release", "Debug", "MinSizeRel", "RelWithDebInfo"), "Unknown config")
    require(data["linker"] in ("mold", "system"), "Unknown linker")
    jobs = data["jobs"]
    require(type(jobs) is int and 0 < jobs < 10000, "Invalid job count")
    groups = []
    unit = "Пар" if ru else "Pairs"
    for key, label in (("clean", ("Clean build · median", "С нуля · медиана")),
                       ("new", ("New edits · total", "Новые правки · сумма"))):
        selected = [r for r in data["pairs"] if r["scenario"] == key and r["comparable"] is True]
        require(bool(selected) == (key in data["summary"]), "Missing summary or measurements")
        if not selected:
            continue
        agg, field = (median, "median_ms") if key == "clean" else (sum, "total_ms")

        def row(name, records, reported):
            times = []
            require(len(records) == reported["pairs"], "Pair count mismatch")
            for driver in ("gcc", "igcc"):
                measurements = [r[driver]["wall_ms"] for r in records]
                require(all(type(n) in (int, float) and 0 < n < 1e12 for n in measurements), "Invalid time")
                value = round(agg(measurements), 4)
                require(value == reported[driver][field], "Summary disagrees with raw pairs")
                times.append(value / 1000)
            groups.append((name, f"{unit} · {len(records)}", times))

        summary = data["summary"][key]
        row(label[ru], selected, summary)
        if key == "new":
            kinds = {r["kind"] for r in selected}
            require(kinds == set(summary["by_kind"]) and kinds <= KINDS.keys(), "Unexpected edit kind")
            if len(kinds) > 1:
                for name, title in KINDS.items():
                    if name in kinds:
                        row(title[ru], [r for r in selected if r["kind"] == name], summary["by_kind"][name])

    cache = "+".join(s for s, k in [("GCC", "gcc_cache"), ("igcc", "igcc_cache")] if data[k]) or "off"
    title = "igcc-pilot   /   " + ("Время сборки" if ru else "Build times")
    subtitle = f"{data['config']}   ·   Ninja -j{jobs}   ·   {data['linker']}   ·   PCH off   ·   ccache {cache}"
    if data["igcc_overrides"] or data["unity_allowed"]:
        subtitle += "   ·   " + ("особые настройки" if ru else "custom settings")
    note = ("Короче — быстрее. У групп своя шкала. Учитываются только сопоставимые пары." if ru else
            "Shorter is faster. Each group has its own scale. Only comparable pairs are shown.")
    require(groups, "No comparable clean or new pairs in this report")
    return chart(title, subtitle, groups, note, ru)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    args = parser.parse_args()
    try:
        require(args.output.suffix == ".svg" and not args.output.is_symlink(), "Choose a regular .svg file")
        if args.output.exists():
            require(MARKER in args.output.read_text(encoding="utf-8"), "Refusing to replace another SVG")
        result = pilot(json.loads(args.report.read_text(encoding="utf-8")), args.lang == "ru")
        with NamedTemporaryFile("w", dir=args.output.parent, delete=False, encoding="utf-8") as f:
            f.write(result)
        Path(f.name).replace(args.output)
        print(args.output)
    except (OSError, KeyError, TypeError, ValueError, OverflowError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
