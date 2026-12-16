#!/usr/bin/env python3
"""Turn the benchmark JSON into a portable Russian HTML report, no dependencies."""
import argparse
from html import escape
import json
import math
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parent
# The complete timings predate the OpenMP routing fix in 0.2.3.
MEASURED_VERSION = "0.2.2-1"
SECTIONS = {
    "projects": ("Проекты · RelWithDebInfo",
                 "Перед каждым запуском Ninja удалены продукты сборки. Время настройки CMake "
                 "и проверки программ исключено. Вариант «только GCC» отключает также "
                 "автоматический выбор линковщика и добавление -pipe. "
                 "Время с заполненным кешем показывает восстановление уже скомпилированных "
                 "файлов. Без очистки или изменений Ninja вообще не запускает компилятор."),
    "iteration": ("Рабочий цикл с Ninja",
                  "После правки кода в исполняемом файле проверяется новый символ. "
                  "Для сравнения приведён GCC с вручную подключёнными ccache и mold. "
                  "Правка заголовка graph.h затрагивает сразу несколько исходников."),
    "comparison-mold": ("Ninja · один и тот же mold",
                        "Каждая сборка начинается в чистом каталоге. Сравни две последние строки. "
                        "Для обеих через CMake выбран mold, выключены кеш и автоматический -pipe. "
                        "Выбор линковщика проверен по секции .comment после сборки. "
                        "Время настройки CMake и проверки исключено."),
    "projects-release": ("Проекты · Release", "Те же три проекта в режиме Release. "
                         "Оба режима igcc без кеша используют системный ld. В этом наборе "
                         "Release не запрашивает отладочные данные. Автоматический -pipe "
                         "не включается, разница первых двух строк igcc показывает разброс."),
    "projects-debug": ("Проекты · Debug", "Те же три проекта в режиме Debug. Вариант без кеша "
                       "использует системный ld. При компиляции с -g драйвер может добавить -pipe."),
    "release-repeat": ("Повторная серия · Release",
                       "Ещё 12 повторов для каждого из трёх проектов. В основную сводку наверху "
                       "они не включены. У двух режимов igcc без кеша после замеров дополнительно "
                       "сопоставлены команды Ninja и решения драйвера."),
    "installed": ("Компиляция одного файла", "Время команды с -c вместе с ассемблером, без кеша."),
    "eigen": ("Шаблоны Eigen", "Ковариационная матрица с комплексными элементами. Кеш отключён."),
    "qcustomplot": ("Qt и QCustomPlot", "Компиляция qcustomplot.cpp по команде из CMake. "
                    "Линковка библиотеки и проверка клиента в это время не входят."),
    "oneshot": ("Сборка одной командой", "Компиляция и линковка программы на Eigen в один вызов. "
                "Начиная с 0.2.0 igcc добавляет -pipe в Debug и оставляет решение GCC в Release."),
    "cli": ("Короткие команды", "Простой запрос версии и минимальная программа на C."),
    "lto-ninja-build": ("Межмодульная оптимизация · Ninja",
                        "Измерена только заключительная линковка одного набора объектов с -flto=auto. "
                        "В igcc 0.2.2-1 используется системный lto1. Три последние строки показывают "
                        "экспериментальные сборки lto1, которых нет в пакете. Вариант mold меняет "
                        "лишь линковщик. Запуск полученной программы проверен вне таймера."),
    "lto-zlib": ("Межмодульная оптимизация · zlib",
                 "Линковка примера из zlib с -flto=auto. Те же варианты lto1, что в опыте с Ninja. "
                 "Проверялся вывод программы. Время проверки исключено."),
}
EXPERIMENTS = {
    "host-files": ("Как собран сам GCC",
                   "Во всех строках исходник пользователя компилирует GCC 14.2. "
                   "Имена вариантов показывают, чем собраны cc1 и cc1plus. В выпуск вошёл "
                   "вариант Clang + BOLT. Один и тот же драйвер Debian, без кеша и -pipe."),
    "host-projects": ("Сравнение на проектах",
                      "Менялись только cc1 и cc1plus. Во всех вариантах один каталог сборки, "
                      "одинаковые флаги и штатный линковщик. SHA-256 всех объектов проверялись "
                      "после каждого запуска. В выпуск вошёл вариант Clang + BOLT."),
    "linkers": ("Линковщики",
                "Время линковки готовых объектов через GCC. Первая строка в каждой группе "
                "соответствует штатному GNU ld.bfd. Запуск готовой программы исключён."),
    "startup": ("Язык драйвера",
                "Упрощённая передача аргументов программе /usr/bin/true. Каждая точка показывает "
                "среднее за 25 запусков. Варианты C и C++ используют один исходник. "
                "Вывод о скорости других задач по этому тесту сделать нельзя."),
}
LABELS = {
    "igcc-core": "igcc, без кеша, авто -pipe", "igcc-empty": "igcc, кеш пуст",
    "igcc-warm": "igcc, кеш заполнен", "igcc-compiler": "igcc, только GCC",
    "igcc-no-pipe": "igcc без -pipe", "gcc-tools": "GCC + ccache + mold",
    "gcc-mold": "GCC + mold",
    "igcc-compiler-mold": "igcc, только GCC + mold",
    "gcc": "GCC", "Debian": "GCC из Debian",
    "Clang+BOLT": "Clang + BOLT", "GCC+BOLT": "GCC + BOLT",
    "Clang-host": "Clang · профиль cc1 и cc1plus",
    "LTO-PGO": "Clang · профиль lto1",
    "LTO-PGO+BOLT": "Профиль lto1 + BOLT",
    "direct": "Напрямую", "bfd": "GNU ld.bfd", "lld": "LLD",
    "static glibc C": "C · статическая glibc", "AArch64 asm": "Ассемблер AArch64",
}
NAMES = {
    "rebuild zlib": "zlib", "rebuild fmtlib": "fmt", "rebuild ninja-build": "Ninja",
    "compile zlib": "zlib · deflate.c · -O2", "compile ninja": "Ninja · build.cc · -O0 -g",
    "compile fmt": "fmt · format.cc · -O2", "Eigen debug": "Eigen · -O0 -g",
    "Eigen release": "Eigen · -O2", "version": "gcc -dumpfullversion",
    "tiny C compile": "Компиляция · -c", "tiny C compile + link": "Компиляция и линковка",
    "empty": "Первая сборка", "edit": "Изменён один файл", "warm": "Объекты удалены, кеш сохранён",
    "header": "Изменён общий заголовок graph.h",
    "compile Eigen debug": "Eigen · -O0 -g", "compile Eigen release": "Eigen · -O2",
    "core zlib": "zlib", "core fmtlib": "fmt", "core ninja-build": "Ninja",
    "link 1 tiny object": "Один маленький объект", "link 9 objects": "9 объектов",
    "link 65 objects": "65 объектов", "link whole libstdc++.a": "Вся статическая libstdc++.a",
    "link Ninja": "Ninja · линковка исполняемого файла",
    "exec true (25 calls/round)": "Стоимость одного запуска",
}


def num(n, digits=1):
    return f"{n:,.{digits}f}".replace(",", "\u202f").replace(".", ",")


def duration(ms):
    if ms >= 1000:
        return num(ms / 1000, 3) + " с"
    return num(ms, 3 if ms < 1 else 2 if ms < 100 else 1) + " мс"


def overview(series, experiments):
    """Keep cached rebuilds separate from compiler timings and from clean builds."""
    def change(rows, candidate, base):
        ratios = [t["median_ms"][candidate] / t["median_ms"][base] for t in rows]
        delta = (statistics.geometric_mean(ratios) - 1) * 100
        return ("−" if delta < 0 else "+") + num(abs(delta), 2) + "%"

    core = experiments["host-files"]["trials"] + experiments["host-projects"]["trials"]
    projects = [t for k, rows in series.items() if k.startswith("projects") for t in rows]
    wins = sum(t["median_ms"]["igcc-empty"] < t["median_ms"]["Debian"] for t in projects)
    edit, = [t for t in series["iteration"] if t["name"] == "edit"]
    items = [
        ("Сам компилятор", change(core, "Clang+BOLT", "Debian"),
         f"{len(core)} задач без кеша, один драйвер GCC"),
        ("Полная пересборка", change(projects, "igcc-empty", "Debian"),
         f"С пустым кешем быстрее в {wins} из {len(projects)} случаев"),
        ("Правка одного файла", change([edit], "igcc", "gcc-mold"),
         "Ninja, по сравнению с G++ и mold"),
    ]
    cards = "".join(f"<div><span>{title}</span><b>{value}</b><small>{note}</small></div>"
                    for title, value, note in items)
    return ('<aside aria-label="Изменение времени сборки">' + cards + '</aside>'
            '<p>Показано изменение времени сборки. Отрицательное значение означает выигрыш. '
            'Для групп задач использовано среднее геометрическое отношений медиан. '
            'Каждая задача имеет одинаковый вес.</p>'
            f'<p>При полной пересборке всех {len(projects)} конфигураций с установленным igcc, '
            'без кеша, автоматического выбора линковщика и добавления -pipe, изменение времени '
            f'составило <strong>{change(projects, "igcc-compiler", "Debian")}</strong>. '
            'Время заполнения кеша входит в результаты по умолчанию. Восстановление объектов '
            'из кеша показано отдельно.</p>')


def trial(t):
    name = escape(NAMES.get(t["name"], t["name"]))
    rounds = t["rounds"]
    times = t["ms"]
    if not isinstance(rounds, int) or rounds <= 0 or not times:
        raise ValueError(f"{name}: missing measurements")
    if times.keys() != t["median_ms"].keys():
        raise ValueError(f"{name}: inconsistent variants")
    for key, values in times.items():
        if len(values) != rounds or not all(math.isfinite(x) and x > 0 for x in values):
            raise ValueError(f"{name}, {key}: invalid times")
        if not math.isclose(t["median_ms"][key], statistics.median(values), abs_tol=6e-5):
            raise ValueError(f"{name}, {key}: median does not match raw times")
    first = next(iter(times))
    base = t["median_ms"][first]
    limit = max(max(v) for v in times.values())
    meta = [str(t[k]) for k in ("config", "sources") if t.get(k)]
    if "ninja_jobs" in t:
        meta.append("-j" + str(t["ninja_jobs"]))
    meta.append("n = " + str(rounds))
    parts = [f'<article><header><h3>{name}</h3><small>{escape(" · ".join(meta))}</small></header>']
    for key, values in times.items():
        median = t["median_ms"][key]
        delta = (median / base - 1) * 100
        change = "база"
        style = "base"
        if key != first:
            style = "lower" if delta < 0 else "higher"
            change = ("−" if delta < 0 else "+") + num(abs(delta)) + "%"
            if abs(delta) < 0.05:
                change, style = "≈ 0%", "base"
            elif base / median >= 2:
                change = num(base / median) + "×"
        label = escape(LABELS.get(key, key))
        bar = 100 * median / limit
        dots = "".join(f'<i style="left:{100*x/limit:.4f}%"></i>' for x in values)
        extra = [f'от {duration(min(values))} до {duration(max(values))}']
        if key in t.get("median_peak_kib", {}):
            extra.append("пик RSS " + num(t["median_peak_kib"][key] / 1024, 0) + " МиБ")
        samples = " · ".join(num(x, 3) for x in values)
        parts.append(f"""<div class="row {style}">
          <span class="label">{label}</span>
          <span class="bar" aria-hidden="true"><b style="width:{bar:.4f}%"></b>{dots}</span>
          <strong>{duration(median)}</strong><em>{change}</em>
          <span class="range">{" · ".join(extra)}</span>
          <span class="samples">Замеры, мс &nbsp; {samples}</span></div>""")
    info = []
    if "object_hashes" in t:
        info.append(f'Сверено объектов по SHA-256 — {len(t["object_hashes"])}')
    if "rebuilt" in t:
        info.append(f'Обновлено объектов за сборку — {len(t["rebuilt"])}')
        counts = t["counters"]["igcc"]
        hits = counts["direct_cache_hit"] + counts["preprocessed_cache_hit"]
        info.append(f'У igcc попаданий в кеш — {hits}, промахов — {counts["cache_miss"]}')
    if "hashes" in t and "trace" in t:
        hashes, trace = t["hashes"], t["trace"]
        if hashes.keys() != times.keys() or trace.keys() != times.keys():
            raise ValueError(f"{name}: missing LTO variant")
        if (any(len(h) != 1 for h in hashes.values()) or
                len({v[0] for k, v in hashes.items() if k != "mold"}) != 1):
            raise ValueError(f"{name}: inconsistent LTO output")
        calls = {(v["wpa"], v["ltrans"]) for v in trace.values()}
        if len(calls) != 1 or min(next(iter(calls))) < 1:
            raise ValueError(f"{name}: inconsistent LTO trace")
        wpa, ltrans = calls.pop()
        info.extend([f'Объектов на входе — {t["objects"]}', f'Вызовы lto1 за одну линковку — '
                     f'{wpa} WPA и {ltrans} LTRANS', 'С ld.bfd программы совпали по SHA-256'])
    if "hot_stats" in t:
        stats = t["hot_stats"]
        info.append("Прямых попаданий ccache за серию с заполненным кешем — "
                    + str(int(stats["direct_cache_hit"])))
    if "control_traces" in t:
        a, b = (t["control_traces"][label] for label in ("compiler", "core"))
        if a != b or not a["decisions"] or sum(a["decisions"].values()) != a["invocations"]:
            raise ValueError(f"{name}: control commands or compiler choices differ")
        info.append(f'Сверены все вызовы igcc без кеша — {a["invocations"]} за сборку')
    if "cache_stats" in t:
        warm = t["cache_stats"].get("igcc-warm", [])
        hits = sum(s["direct_cache_hit"] + s["preprocessed_cache_hit"] for s in warm)
        misses = sum(s["cache_miss"] for s in warm)
        info.append(f"При сохранённом кеше попаданий {hits}, промахов {misses}")
    if "mold_targets" in t:
        targets = t["mold_targets"]
        names = targets.get("GCC", {}).keys()
        if not names or targets.keys() != times.keys():
            raise ValueError(f"{name}: missing mold comparison")
        for mode, outputs in targets.items():
            if outputs.keys() != names or not all(isinstance(flag, bool) for flag in outputs.values()):
                raise ValueError(f"{name}: inconsistent ELF target set")
            if mode.endswith("-mold") and not all(outputs.values()):
                raise ValueError(f"{name}: mold missing in {mode}")
            if mode in ("GCC", "igcc-compiler") and any(outputs.values()):
                raise ValueError(f"{name}: baseline already linked with mold")
        change = 100 * (t["median_ms"]["igcc-compiler-mold"] / t["median_ms"]["gcc-mold"] - 1)
        sign = "−" if change < 0 else "+"
        info.append(f"Проверено целей ELF в каждой сборке — {len(names)}")
        info.append(f"С одним и тем же mold без кеша и автоматического -pipe — {sign}{num(abs(change), 2)}%")
    for field, noun in (("sha256", "Объекты"), ("object_sha256", "Объекты"),
                        ("elf_sha256", "Программы")):
        if field in t:
            digests = set(h for v in t[field].values() for h in v)
            if (times.keys() != t[field].keys() or not all(t[field].values())
                    or len(digests) != 1):
                raise ValueError(f"{name}: results differ, check {field}")
            info.append(noun + " совпали по SHA-256")
    if info:
        parts.append('<footer>' + " · ".join(info) + '</footer>')
    return "".join(parts) + "</article>"


def render(paths, research=None):
    menu, groups, details = [], [], []
    packages, machines = set(), set()
    release_info = None
    series = {}

    def add(key, title, text, rows):
        index = len(groups)
        menu.append(f'<a href="#set{index}">{escape(title)}</a>')
        articles = "".join(trial(t) for t in rows)
        if not articles:
            raise ValueError(f"empty section: {key}")
        groups.append(f'<section id="set{index}"><h2>{escape(title)}</h2>'
                      f'<p>{escape(text)}</p>{articles}</section>')

    def record(path, data, experiment=False):
        versions = data.get("versions", {})
        package = versions.get("installed_igcc", ["—"])[0]
        if experiment:
            package = "независимый эксперимент"
        else:
            packages.add(package)
        machines.add(data["machine"])
        meta = [path.name, data["time"], package, data["machine"], f'{data["cpus"]} CPU',
                versions.get("gcc", "")]
        details.append("<li>" + escape(" · ".join(meta)) + "</li>")

    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not data["trials"]:
            raise ValueError(f"no trials: {path}")
        if research:
            current = data["versions"]["installed_igcc"]
            if not current or current[0] != "igcc " + path.parent.name:
                raise ValueError(f"not the requested release: {path}")
            if release_info is not None and current != release_info:
                raise ValueError(f"compiler changed during release measurements: {path}")
            release_info = current
            series[path.stem] = data["trials"]
        key = path.stem
        if "cache_stats" in data["trials"][0] and not (research and key == "comparison-mold"):
            title = "Проект CMake"
            text = ("Каждый запуск использует свежий каталог сборки. В режиме «только GCC» "
                    "отключены кеш, автоматический выбор mold и добавление -pipe.")
            if "mold_targets" in data["trials"][0]:
                text += " В двух последних строках выбран один и тот же mold, кеш выключен."
        else:
            title, text = SECTIONS.get(key, (key, "Базовый вариант указан в первой строке."))
        add(key, title, text, data["trials"])
        record(path, data)

    if research:
        # These runs used /usr/bin/gcc with private candidate directories or
        # separate microbenchmarks. The package then installed was not invoked.
        inputs = {}
        for stem in ("host-files", "host-projects", "components", "tuning", "startup"):
            path = research / f"{stem}.json"
            inputs[stem] = json.loads(path.read_text(encoding="utf-8"))
            record(path, inputs[stem], experiment=True)
        if inputs["host-files"]["candidate_sha256"] != inputs["host-projects"]["candidate_sha256"]:
            raise ValueError("different compiler candidates across experiments")
        links = [t for k in ("components", "tuning") for t in inputs[k]["trials"]
                 if t["name"].startswith("link ")]
        for key, (title, text) in EXPERIMENTS.items():
            add(key, title, text, links if key == "linkers" else inputs[key]["trials"])
    template = (ROOT / "report.html").read_text(encoding="utf-8")
    brand = ["igcc" if len(packages) != 1 or "—" in packages else packages.pop()]
    if len(machines) == 1:
        brand.append(machines.pop())
    template = template.replace("<!--version-->", escape(" · ".join(brand)))
    template = template.replace("<!--overview-->", overview(series, inputs) if research else "")
    return template.replace("<!--metadata-->", "".join(details)).replace(
        "<!--links-->", "".join(menu)).replace("<!--results-->", "".join(groups))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("json", nargs="*", type=Path, help="default: installed release measurements")
    args = p.parse_args()
    version = MEASURED_VERSION
    default = ROOT.parent / "docs/results" / version
    paths = args.json or [default / f"{key}.json" for key in SECTIONS]
    html = render(paths, research=None if args.json else default.parent)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(html, encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
