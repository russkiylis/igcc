#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the same Qt edits across GCC, igcc and Clang. No compilation in this verifier."""
from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import median
import sys
import tempfile

from verify import check, require

HERE = Path(__file__).resolve().parent
DATA = HERE / "three"
sys.path.insert(0, str(HERE.parents[1] / "tools"))
from igcc_bars import chart

HOSTS = {"ryzen": ("Ryzen 5 3600", "x86_64", 6),
         "intel": ("Core i3 M 380", "x86_64", 2),
         "arm": ("ARM64 VM", "aarch64", 4)}
EXTRA = {"ryzen-release": "Release", "ryzen-relwithdebinfo": "RelWithDebInfo"}
MODES = ("gcc", "igcc", "igcc-nocache", "clang")
STEPS = {"clean": 18, "local": 1, "spread": 4, "private": 4, "public": 16}
LABELS = (("Clean build", "С нуля"), ("One .cpp", "Один .cpp"), ("Four .cpp files", "Четыре .cpp"),
          ("Private header", "Частный заголовок"), ("Shared header", "Общий заголовок"),
          ("Sum of four edit medians", "Сумма медиан четырёх правок"))


def summarize(data, host, *, version="0.4.0"):
    if host == "arm-j2":
        arch, jobs = "aarch64", 2
    else:
        _, arch, jobs = HOSTS["ryzen" if host in EXTRA else host]
    require(data["machine"] == arch and data["jobs"] == jobs and data["rounds"] == 4,
            "host or run count")
    require(data["schema"] == 2 and data["kind"] == "qt" and data["config"] == EXTRA.get(host, "Debug")
            and data["units"] == 17 and data["linker"] == "mold" and list(data["steps"]) == list(STEPS)
            and list(data["modes"]) == list(MODES), "different experiment")
    tools = data["tools"]
    require(tools["package"].split() == ["igcc", version] and tools["Qt5Core"].startswith("5.15.")
            and tools["Eigen"] and tools["QCustomPlot"].startswith("qcustomplot-"), "versions")
    release = json.loads((HERE.parents[1] / "releases/0.4.0/amd64/qt-direct040.json").read_text())
    require(tools["qcustomplot.h"] == release["tools"]["qcustomplot.h"]
            and data["initial_sha256"] == release["initial_sha256"], "fixture or header")
    for name, config in data["modes"].items():
        clang = name == "clang"
        require(config["compiler_id"] == ("Clang" if clang else "GNU")
                and config["compiler"] == ("19.1.7" if clang else "14.2.0"), "compiler identity")
        require("-DPLOT_HEADERS=$UPSTREAM/" + tools["QCustomPlot"] in config["options"]
                and not any("LAUNCHER" in f for f in config["options"]), "source or launcher")
    with tempfile.TemporaryDirectory() as d:
        timings = check(data, root=Path(d))
    result = {}
    for key, count in STEPS.items():
        rows = [{s["mode"]: s for s in c["samples"]} for c in data["trials"] if c["step"] == key]
        require(len(rows) == 4 and all(r["objects"] == count for pair in rows for r in pair.values()),
                "object count")
        result[key] = {}
        for mode in MODES:
            values = [p[mode]["ms"] for p in rows]
            result[key][mode] = dict(ms=timings[key][mode], minimum=min(values), maximum=max(values),
                                     wins=sum(p[mode]["ms"] < p["gcc"]["ms"] for p in rows),
                                     cpu_ms=median(p[mode]["cpu_ms"] for p in rows),
                                     link_ms=median(p[mode]["link_ms"] for p in rows))
    result["fresh"] = {m: dict(ms=sum(timings[s][m] for s in STEPS if s != "clean")) for m in MODES}
    return result


def saving(step, name="igcc", base="gcc"):
    return 100 * (1 - step[name]["ms"] / step[base]["ms"])


def images(results, ru):
    title = "Qt 5.15   /   " + ("Четыре новые правки" if ru else "Four fresh edits")
    subtitle = ("C++20 · Debug · Ninja + mold · Без PCH, unity и попаданий в кеш" if ru else
                "C++20 · Debug · Ninja + mold · No PCH, unity builds or cache hits")
    note = ("Сумма четырёх медиан. Сравнивай полоски в пределах одной машины. Короче — быстрее." if ru else
            "Sum of four medians. Each machine has its own scale. Shorter is faster.")
    groups = []
    for host, (name, _, jobs) in HOSTS.items():
        steps = results[host]
        def values(key):
            return [steps[key][m]["ms"]/1000 for m in ("gcc", "igcc", "clang")]
        groups.append((name, f"-j{jobs}", values("fresh")))
        detail = [(labels[ru], "", values(step)) for labels, step in zip(LABELS, STEPS)]
        foot = ("Четыре повтора на сценарий. Шкала своя для каждой группы. Короче — быстрее." if ru else
                "Four runs per scenario. Each group has its own scale. Shorter is faster.")
        yield host, chart(f"{name}   /   Qt 5.15   /   -j{jobs}", subtitle, detail, foot, ru)
    yield "fresh", chart(title, subtitle, groups, note, ru)
    groups = []
    for host, config in {"ryzen": "Debug", **EXTRA}.items():
        row = results[host]["fresh"]
        groups.append((config, "", [row[m]["ms"]/1000 for m in ("gcc", "igcc", "clang")]))
    note = ("Сумма медиан четырёх правок. Для всех режимов одна шкала времени." if ru else
            "Four edit medians added together. All configurations share one scale.")
    yield "configs", chart("Ryzen 5 3600   /   Qt 5.15   /   -j6", subtitle.replace("Debug · ", ""),
                           groups, note, ru, common_scale=True)


def table(results, ru):
    def fmt(n, digits=3):
        value = f"{n:.{digits}f}"
        return value.replace(".", ",") if ru else value
    lines = []
    for host, (name, _, jobs) in HOSTS.items():
        steps = results[host]
        lang = "-ru" if ru else ""
        link = "Полоски" if ru else "Bars"
        log = "Замеры" if ru else "Raw runs"
        lines.extend([f"### {name} · -j{jobs}", "",
                      f"[{link}]({host}{lang}.svg) · [{log}]({host}.json)", "",
                      ("| Сценарий | GCC | igcc | igcc без кеша | Clang | Время igcc к GCC |" if ru else
                       "| Scenario | GCC | igcc | igcc cache off | Clang | igcc time vs GCC |"),
                      "|---|---:|---:|---:|---:|---:|"])
        for labels, key in zip(LABELS, [*STEPS, "fresh"]):
            row = steps[key]
            times = [row[m]["ms"] for m in MODES]
            delta = -saving(row)
            sign = "−" if delta < 0 else "+"
            cells = [labels[ru]] + [f"**{fmt(v/1000)}**" if v == min(times) else fmt(v/1000) for v in times]
            lines.append("| " + " | ".join([*cells, sign + fmt(abs(delta), 1) + "%"]) + " |")
        lines.append("")
    if ru:
        lines.extend(["### Тот же Ryzen с оптимизацией", "",
                      "![Как меняется время пересборки на Ryzen](configs-ru.svg)", "",
                      "Поменяли только профиль CMake. В таблице секунды для обычного igcc и двух других компиляторов. "
                      "В каждой паре слева чистая сборка, справа сумма для новых правок.", "",
                      "| Режим | GCC | igcc | Clang |", "|---|---:|---:|---:|"])
    else:
        lines.extend(["### Build configurations on the same Ryzen", "",
                      "![Rebuild time by configuration](configs.svg)", "",
                      "Only the CMake configuration changes. Each pair shows clean build / sum for new edits, "
                      "in seconds, using default settings for igcc.", "",
                      "| Configuration | GCC | igcc | Clang |", "|---|---:|---:|---:|"])
    for key, name in {"ryzen": "Debug", **EXTRA}.items():
        cells = [f"[{name}]({key}.json)"]
        for mode in ("gcc", "igcc", "clang"):
            cells.append(" / ".join(fmt(results[key][s][mode]["ms"]/1000) for s in ("clean", "fresh")))
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")
    if ru:
        lines.extend(["### Разброс времени в виртуальной машине", "",
                      "С четырьмя заданиями одинаковая сборка igcc менялась по времени больше чем втрое. "
                      "Проверили отдельно [два задания](arm-j2.json) с теми же программами и порядком. "
                      "Слева медиана чистой сборки, в скобках минимум и максимум, справа сумма для правок. "
                      "Оба прогона оставлены в отчёте. Различия среды между прогонами не контролировались. "
                      "По небольшим разрывам в такой серии нельзя надёжно ранжировать компиляторы.", "",
                      "| Задания | Компилятор | С нуля, с | Четыре правки, с |", "|---|---|---:|---:|"])
    else:
        lines.extend(["### Variation in the VM", "",
                      "With four jobs the longest clean run of igcc took over three times as long as the shortest. "
                      "We repeated the same sequence with [two jobs](arm-j2.json). "
                      "Clean build medians include the observed range. We retained both series. "
                      "Host conditions were not controlled between runs. Small differences here are inconclusive.", "",
                      "| Jobs | Compiler | Clean, s | Four edits, s |", "|---|---|---:|---:|"])
    for host, jobs in (("arm", 4), ("arm-j2", 2)):
        for mode in MODES:
            clean = results[host]["clean"][mode]
            lo, mid, hi = [fmt(clean[f]/1000) for f in ("minimum", "ms", "maximum")]
            total = fmt(results[host]["fresh"][mode]["ms"]/1000)
            lines.append(f"| {jobs} | {mode} | {mid} ({lo}–{hi}) | {total} |")
    lines.append("")
    return "\n".join(lines)


def report(results):
    return """# Qt 5.15 edits with GCC, igcc and Clang

[По-русски](#правки-в-qt-515)

How long does it take to get a new executable after a real change? The same 17-source [mini project](../qt/) uses C++20, Qt, QThread, PIMPL, Eigen and QCustomPlot headers. A clean build creates 18 objects including the generated moc unit. This is a small workload for testing changes between releases. Full Qt 6.8.2 has [separate measurements](../../../releases/0.4.0/github/).

![Four fresh edits on three machines](fresh.svg)

Times are in seconds. Each cell is the median of four Ninja runs, including the link. The last row adds the four edit medians. The shared header affects 16 objects and usually accounts for most of that sum. Compare individual rows for your workflow. The bold number is the lowest observed median or sum, with no significance claim.

""" + table(results, False) + """
### Method

The three-host comparison uses Debug. All configurations use Debian 13, Ninja and mold without PCH or unity. The charts show GCC 14.2, stock settings of igcc 0.4.0 and Clang 19.1.7. Tables also show igcc with `IGCC_CACHE=0`. Default igcc records misses in an isolated ccache. It serves no hits here. Cache lookup, compression and storage may change the result. The disabled mode also measures a complete compiler invocation.

Each round builds from scratch, changes one source, then four sources, then a private header and finally a shared header. All modes see the same revisions. The order is shuffled per scenario and reversed in the following round. Each build must produce the expected objects and the running program must return the expected numeric result. CMake configuration and execution checks are outside the timer. These checks do not establish byte identity across compilers.

[Run and verify](#повторение)

## Правки в Qt 5.15

Сколько ждать готовой программы после новой правки? Используем [мини-проект](../qt/) из 17 исходников с C++20, Qt, QThread, PIMPL, Eigen и заголовками QCustomPlot. С учётом файла от moc при сборке с нуля получается 18 объектов. Для полного Qt 6.8.2 есть [свои результаты](../../../releases/0.4.0/github/).

![Четыре новые правки на трёх машинах](fresh-ru.svg)

В таблице время в секундах. Каждая ячейка содержит медиану четырёх запусков Ninja вместе с линковкой. В последней строке сложены четыре медианы для свежих правок. Общий заголовок затрагивает 16 объектов и обычно занимает большую часть суммы. Для своей работы смотри соответствующую строку. Жирным отмечено минимальное время без утверждения о статистической значимости разницы.

""" + table(results, True) + """
### Методика

На трёх машинах сравниваем Debug. Во всех режимах используем Debian 13, Ninja и mold. PCH и unity выключены. На графиках показаны GCC 14.2, штатный igcc 0.4.0 и Clang 19.1.7. В таблицах добавлен igcc с `IGCC_CACHE=0`. Штатный igcc заполняет отдельный ccache. В этом опыте все запросы заканчиваются промахом. Проверка, упаковка и запись объектов могут отнимать время. Пользу возврата к старой версии измеряем [отдельно](../README.md#отмена-правок-и-тёплый-кеш).

Каждый круг начинаем со сборки с нуля, затем меняем один исходник, четыре исходника, частный заголовок и общий заголовок. Все режимы получают одинаковые изменения. Для каждого сценария перемешиваем порядок и в следующем круге обращаем его. После каждого запуска сверяем затронутые объекты и численный ответ программы. Настройка CMake и проверка результата проходят вне таймера. Побайтовую идентичность между компиляторами здесь не проверяем.

### Повторение

Выполняй из корня репозитория. `UPSTREAM` указывает на каталог с исходниками QCustomPlot. Подставь число заданий своего стенда. Для дополнительных замеров на Ryzen меняли `--config Debug` на `--config Release` и `--config RelWithDebInfo`. Результаты записывай в новый файл. Сценарий запускает CMake во временном дереве и удаляет его после проверки.

~~~sh
export UPSTREAM=/path/to/upstream
python3 -B bench/edit/run.py my-qt-edits.json --kind qt --units 17 --jobs 6 \\
  --rounds 4 --config Debug --linker mold --steps clean local spread private public \\
  --modes gcc igcc igcc-nocache clang
python3 -B bench/edit/verify.py my-qt-edits.json
python3 -B bench/edit/score.py my-qt-edits.json

# Сверка опубликованных измерений, таблиц и графиков без компиляции
python3 -B bench/edit/three.py
~~~
"""


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--write", action="store_true")
    p.add_argument("--json", action="store_true", help="include ranges, wins vs GCC, CPU and link times")
    args = p.parse_args()
    results = {h: summarize(json.loads((DATA / f"{h}.json").read_text()), h) for h in (*HOSTS, *EXTRA, "arm-j2")}
    artifacts = {"README.md": report(results)}
    for ru in (False, True):
        for name, svg in images(results, ru):
            artifacts[name + ("-ru" if ru else "") + ".svg"] = svg
    for name, text in artifacts.items():
        path = DATA / name
        if args.write:
            path.write_text(text)
        require(path.read_text() == text, "stale " + name)
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for host, steps in results.items():
            print(host, *(f"{key} {saving(row):+.2f}%" for key, row in steps.items()))


if __name__ == "__main__":
    main()
