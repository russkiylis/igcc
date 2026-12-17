#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Produce an English/Russian release table from the verified measurements."""
from pathlib import Path
import argparse
import json
import lzma
from math import fsum
import sys

import paths

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from igcc_bars import chart

HERE = Path(__file__).resolve().parents[2] / "releases/0.4.0/fleet"
PROJECTS = {"onetbb": "oneTBB", "protobuf": "Protobuf", "openssl": "OpenSSL",
            "ffmpeg": "FFmpeg", "opencv": "OpenCV"}
HOSTS = {"pc": "Ryzen 5 3600", "x86": "Core i3 M 380", "arm": "ARM64 VM"}


def table(rows, ru):
    heading = (["Проект", "Стенд", "Объектов GCC", "GCC, с", "igcc, с", "Clang, с",
                "Время igcc к GCC", "Идентичных .o"] if ru else
               ["Project", "Machine", "GCC objects", "GCC, s", "igcc, s", "Clang, s",
                "igcc time vs GCC", "Identical .o"])
    result = ["| " + " | ".join(heading) + " |", "|---|---|---:|---:|---:|---:|---:|---:|"]
    for row in rows:
        host, proj = row["machine"], row["project"]
        t = row["trials"]
        g, i, c = times = [t[d]["seconds"] for d in ("gcc", "igcc", "clang")]
        rendered = []
        for j, value in enumerate(times):
            txt = f"{value:.2f}"
            if ru:
                txt = txt.replace(".", ",")
            if row["same_clang_set"] and value == min(times):
                txt = "**" + txt + "**"
            if not row["same_clang_set"] and j == 2:
                txt += " †"
            rendered.append(txt)
        delta = f"{100 * (i/g - 1):+.1f}%"
        if ru:
            delta = delta.replace(".", ",")
        key = f"[{PROJECTS[proj]}]({host}/{proj}.json.xz)"
        fields = [key, HOSTS[host], str(t["gcc"]["objects"]), *rendered, delta,
                  str(row["identical"])]
        result.append("| " + " | ".join(fields) + " |")
    return "\n".join(result)


def totals(rows):
    """Only add elapsed times for a complete, comparable set on each individual host."""
    expected = {(host, project) for host in HOSTS for project in PROJECTS}
    if len(rows) != len(expected) or {(r["machine"], r["project"]) for r in rows} != expected:
        return []
    if not all(r["same_clang_set"] for r in rows):
        return []
    groups = []
    for host, name in HOSTS.items():
        entries = [r for r in rows if r["machine"] == host]
        jobs = {r["jobs"] for r in entries}
        if len(jobs) != 1:
            return []
        times = [fsum(r["trials"][d]["seconds"] for r in entries) for d in ("gcc", "igcc", "clang")]
        groups.append((name, f"-j{jobs.pop()}", times))
    return groups


def figures(rows):
    combined = totals(rows)
    if combined:
        yield "totals.svg", chart(
            "igcc   /   Five clean builds per compiler",
            "oneTBB   ·   Protobuf   ·   OpenSSL   ·   FFmpeg   ·   OpenCV",
            combined, "Sum of build times only. One scale per machine. No PCH, unity or object cache.")
        yield "totals-ru.svg", chart(
            "igcc   /   Пять чистых сборок на каждом компиляторе",
            "oneTBB   ·   Protobuf   ·   OpenSSL   ·   FFmpeg   ·   OpenCV",
            combined, "Сумма времени сборок. У каждой машины своя шкала. Без PCH, unity и кеша объектов.", ru=True)

    for machine, label in HOSTS.items():
        series = [r for r in rows if r["machine"] == machine]
        if not series:
            continue
        groups = []
        for item in series:
            trials = item["trials"]
            values = [trials[d]["seconds"] for d in ("gcc", "igcc", "clang")]
            detail = "1 run per compiler" if item["same_clang_set"] else "Clang built a different object set"
            groups.append((PROJECTS[item["project"]], detail, values))
        yield machine + ".svg", chart(
            "igcc   /   " + label,
            f"Clean builds   ·   {series[0]['jobs']} jobs   ·   PCH off   ·   unity off   ·   ccache off",
            groups, "Shorter is faster. Each project has its own scale. Setup and checks are timed separately.")


def links(rows, ru):
    links = []
    for machine, label in HOSTS.items():
        if any(r["machine"] == machine for r in rows):
            links.append(f"[{label}]({machine}.svg)")
    text = ("**Графики**  " if ru else "**Charts**  ") + " · ".join(links)
    if totals(rows):
        text += ("\n\n![Время пяти чистых сборок на каждом стенде](totals-ru.svg)\n\n"
                 "В каждой группе сложили пять времён по исходным журналам до округления. "
                 "Дольше идущие сборки сильнее влияют на итог. Сравнивай полоски внутри одной машины."
                 if ru else
                 "\n\n![Total time for five fresh builds on each machine](totals.svg)\n\n"
                 "Each bar sums five build times before rounding. Longer builds have more weight. "
                 "Compare bars within a machine.")
    return text


def replays(rows):
    # Keep the first-pass identity columns intact and derive the second pass independently.
    total, initial = 0, 0
    extra = {"pc": 0, "x86": 0}
    for row in rows:
        host, project = row["machine"], row["project"]
        if host == "pc":
            total += row["trials"]["gcc"]["objects"]
            initial += row["identical"]
        if (host != "pc" or project == "onetbb") and not (host == "x86" and project == "protobuf"):
            continue
        base = HERE / host
        bundle = json.loads(lzma.decompress((base / (project + ".json.xz")).read_bytes()))
        result = paths.verify(bundle, host, json.loads((base / (project + "-paths.json")).read_text()), project)
        paths.require(result["remaining"] == 0 and result["identical"] == row["identical"],
                      "unexpected same-tree result")
        extra[host] += result["identical_after_replay"]
    paths.require(total == initial + extra["pc"] == 4832 and extra["x86"] == 109, "incomplete x86 replay")
    return initial, extra["pc"]


def render(rows):
    n = len(rows) * 3
    initial, replayed = replays(rows)
    return f"""# GCC, igcc and Clang on five projects

**{n} of 45 clean builds verified.** Each row covers three fresh builds and three successful smoke tests. [Projects, flags and reproduction](../../../bench/fleet/) · [Machine-readable summary](summary.json) · [Pinned GitHub sources](../../../bench/fleet/sources.json)

{links(rows, False)}

{table(rows, False)}

Each value is one wall-clock measurement. Negative percentages mean less waiting with igcc. GCC 14.2, igcc 0.4.0 and Clang 19.1.7 ran sequentially on Debian 13. Ryzen uses ten jobs and the other machines four. The order rotates. Setup and smoke tests are outside the timed section. PCH, unity and object cache are disabled.

The last column counts byte-identical GCC and igcc objects. Absolute paths, embedded compiler names and generated inputs can change the bytes. A smoke test covers selected behavior only. A dagger marks a different Clang object set, where no winner is highlighted. Click a project name to download the compressed JSON with logs, checksums, execution order and peak process memory.

**Same-tree check on Ryzen.** {initial:,} of 4,832 objects matched immediately. System GCC reproduced all {replayed} remaining objects using the original igcc paths and generated inputs. This check is outside the timers. [Protobuf](pc/protobuf-paths.json) · [OpenSSL](pc/openssl-paths.json) · [FFmpeg](pc/ffmpeg-paths.json) · [OpenCV](pc/opencv-paths.json). On the [Core i3](x86/protobuf-paths.json) we repeated the check for Protobuf only, matching the other 109 of 200 files.

---

# GCC, igcc и Clang на пяти проектах

**Проверено {n} из 45 чистых сборок.** В строке три сборки с нуля и три успешные проверки запуска. [Проекты, флаги и команды](../../../bench/fleet/) · [Сводка в JSON](summary.json) · [Ревизии исходников](../../../bench/fleet/sources.json)

{links(rows, True)}

{table(rows, True)}

Каждое время получено за один запуск. Минус в столбце сравнения означает экономию времени при переходе с GCC на igcc. GCC 14.2, igcc 0.4.0 и Clang 19.1.7 работали по очереди на Debian 13. На Ryzen использовалось десять заданий, на остальных машинах по четыре. Порядок менялся. Настройка и проверка запуска измерены отдельно. PCH, unity и кэш объектов отключены.

Последняя колонка показывает число побайтно одинаковых объектов GCC и igcc. На байты могут влиять пути, названия компиляторов и генерируемые входы. Короткая проверка запуска охватывает отдельные сценарии. Знак † отмечает другой набор объектов Clang, в такой строке лучшее время не выделяем. По названию проекта можно скачать сжатый JSON с журналами, хешами, порядком запусков и пиковым расходом памяти одного процесса.

**Повтор на Ryzen.** Сразу совпали {initial} из 4 832 объектов. Системный GCC воспроизвёл все оставшиеся {replayed} при одинаковых путях и сгенерированных входах. Время повторной проверки в таблицу не входит. [Protobuf](pc/protobuf-paths.json) · [OpenSSL](pc/openssl-paths.json) · [FFmpeg](pc/ffmpeg-paths.json) · [OpenCV](pc/opencv-paths.json). На [Core i3](x86/protobuf-paths.json) так проверили только Protobuf, совпали ещё 109 из 200 файлов.
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    rows = json.loads((HERE / "summary.json").read_text())["rows"]
    for name, expected in [("README.md", render(rows)), *figures(rows)]:
        dest = HERE / name
        if args.write:
            dest.write_text(expected)
        elif dest.read_text() != expected:
            raise SystemExit("Run bench/fleet/table.py --write after verifying the new results")
