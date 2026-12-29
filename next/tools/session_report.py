#!/usr/bin/python3 -I
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read one local igcc-lab --report. No project directory, compiler or network is needed."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median
import sys


MODES = ("single", "literal", "nested", "qml")
RESULTS = {
    "initial build", "edit limit", "no leading includes", "prefix diagnostic",
    "changed search", "time macro", "prefix refused", "diagnostic", "compiler failure",
    "compiler unavailable", "promotion refused", "invalid outputs", "changed source",
    "mismatch", "busy", "setup refused", "FileNotFoundError", "PermissionError",
    "OSError", "ValueError", "TimeoutError", "BrokenPipeError",
}
COUNTS = ("launched", "served", "reused", "verified", "direct")
VERSIONS = ("0.5.1~lab2", "0.5.1~lab3", "0.5.1~lab4", "0.5.1~lab5")


def check(ok):
    if not ok:
        raise ValueError("inconsistent lab session")


def integer(x):
    check(type(x) is int and 0 <= x < 2**63)
    return x


STREAM = ("attempts", "accepted", "before_done", "early_bytes", "bytes")


def inspect_step(step, checked, allow_overlap=False, *, guards=False, keep=False):
    counters = {name: integer(step[name]) for name in COUNTS}
    elapsed = integer(step["ns"])
    status = step["status"]
    check(type(status) is int and -(2**31) <= status < 2**31 and
          0 <= integer(step["plan_ns"]) <= elapsed and type(step["reused_plan"]) is bool)
    events, results = step["events"], step["results"]
    check(isinstance(events, list) and len(events) <= counters["launched"])
    check(isinstance(results, dict) and all(integer(n) > 0 for n in results.values()))
    path = Counter()
    reasons = Counter()
    different = Counter()
    seen = Counter()
    reused = 0
    stream = dict.fromkeys(STREAM, 0)
    special = dict.fromkeys(("guarded", "retained", "retained_reuse"), 0)
    for e in events:
        mode, outcome = e["mode"], e["result"]
        check(mode in MODES and isinstance(outcome, str) and 0 <= integer(e["ns"]) <= elapsed)
        seen[outcome] += 1
        if "guarded" in e:
            check(guards and e["guarded"] is True and mode == "nested")
            special["guarded"] += outcome == "shared"
        if "kept_file" in e:
            check(keep and e["kept_file"] is True and mode == "single")
            special["retained"] += outcome == "shared"
            special["retained_reuse"] += outcome == "shared" and "setup_ns" not in e
        if "overlap" in e:
            check(allow_overlap and e["overlap"] is True and
                  (mode == "single" or (mode == "nested" and e["body"] is True)))
            stream["attempts"] += 1
            if outcome == "shared":
                size, early = integer(e["bytes"]), integer(e["early_bytes"])
                check(0 < size <= 192 * 1024 * 1024 and early <= size)
                stream["accepted"] += 1
                stream["before_done"] += int(early > 0)
                stream["bytes"] += size
                stream["early_bytes"] += early
        else:
            check("early_bytes" not in e and "bytes" not in e)
        if outcome == "shared":
            check(("check_ns" in e) == checked)
            reused += "setup_ns" not in e
            path[mode] += 1
            continue
        # Never use arbitrary input strings as keys in the summary.
        reasons[outcome if outcome in RESULTS else "other"] += 1
        if outcome == "mismatch":
            check(checked and status != 0 and isinstance(e["different"], list) and e["different"])
            for item in e["different"]:
                check(item in ("obj", "deps", "diagnostics", "status"))
                different[item] += 1

    # The native client also forwards commands with no eligible task. They
    # contribute to launched and direct but have no individual event record.
    missing = counters["launched"] - len(events)
    if missing:
        reasons["unmatched"] = missing
    check(dict(seen) == results and sum(path.values()) == counters["served"]
          and reused == counters["reused"] and sum(reasons.values()) == counters["direct"]
          and counters["verified"] == (counters["served"] if checked else 0))
    return dict(ns=elapsed, plan_ns=step["plan_ns"], status=status, modes=dict(path),
                reasons=dict(reasons), different=dict(different), stream=stream, special=special, **counters)


def summarize(data):
    check(isinstance(data, dict) and integer(data["format"]) == 1 and data["version"] in VERSIONS)
    check(1 <= integer(data["jobs"]) <= 64 and type(data["check"]) is bool
          and type(data["interactive"]) is bool and data.get("mode", "build") in ("build", "edit"))
    check(isinstance(data["steps"], list) and data["steps"])
    has_option = data["version"] in ("0.5.1~lab4", "0.5.1~lab5") and data.get("mode") == "edit"
    extended = has_option and data["version"] == "0.5.1~lab5"
    for name in ("guards", "keep"):
        check((name in data) == extended and type(data.get(name, False)) is bool)
    overlap = data.get("overlap", False)
    check(("overlap" in data) == has_option and type(overlap) is bool and
          (not overlap or (data["interactive"] and data["jobs"] > 1)))
    rows = [inspect_step(r, data["check"], overlap and i > 0,
                         guards=data.get("guards", False), keep=data.get("keep", False))
            for i, r in enumerate(data["steps"])]
    check(data["interactive"] or len(rows) == 1)
    check(not any(r["different"] for r in rows[:-1]))
    total = {name: sum(r[name] for r in rows) for name in COUNTS}
    if has_option:
        total.update(overlap=overlap, stream={k: sum(r["stream"][k] for r in rows) for k in STREAM})
    if extended:
        total.update(guards=data["guards"], keep=data["keep"],
                     special={k: sum(r["special"][k] for r in rows) for k in rows[0]["special"]})
    for name in ("modes", "reasons", "different"):
        c = Counter()
        for row in rows:
            c.update(row[name])
        total[name] = dict(c)
    useful = [r["ns"] for r in rows[1:] if not r["status"] and r["launched"]]
    closed = "close_ns" in data
    close = integer(data.get("close_ns", 0))
    total.update(version=data["version"], mode=data.get("mode", "build"), jobs=data["jobs"],
                 checked=data["check"], closed=closed, steps=len(rows), close_ns=close if closed else None,
                 failed=sum(bool(r["status"]) for r in rows), last_status=rows[-1]["status"],
                 ns=sum(r["ns"] for r in rows) + close, plan_ns=sum(r["plan_ns"] for r in rows),
                 first_ns=rows[0]["ns"], subsequent_builds=len(useful),
                 subsequent_median_ns=median(useful) if useful else None)
    return total, rows


HINTS = {
    "initial build": ("An individual file used the ordinary compiler on the first build.",
                      "Первую сборку отдельного файла выполнил обычный компилятор."),
    "edit limit": ("This step reached the limit on new parsers.",
                   "На этом шаге уже открыто предельное число новых процессов разбора."),
    "unmatched": ("No matching command in the plan. Refresh it with r if settings changed.",
                  "В плане нет такой команды. Если менялись настройки, обнови план клавишей r."),
    "changed search": ("Header lookup changed. Check include directories and symlinks.",
                       "Изменился поиск заголовка. Проверь каталоги подключения и символические ссылки."),
    "time macro": ("A time-dependent macro prevents reuse.",
                   "Макрос зависит от времени и мешает повторному использованию."),
    "no leading includes": ("No supported block of includes at the start of the file.",
                            "В начале файла нет подходящей группы директив #include."),
    "promotion refused": ("The parser could not retain an additional part of the file.",
                          "Не удалось сохранить разбор ещё одной части файла."),
    "prefix refused": ("The compiler declined to reuse the beginning of the file.",
                       "Компилятор отказался повторно использовать начало файла."),
    "changed source": ("Source changed during compilation. Save and rerun the build.",
                       "Исходник изменился во время компиляции. Сохрани файл и повтори сборку."),
    "busy": ("No parser was free for this command.",
             "Для этой команды не нашлось свободного процесса разбора."),
    "ValueError": ("Validation declined reuse. Check for changes to headers or options.",
                   "Повторное использование не прошло проверку. Проверь изменения заголовков и флагов."),
    "mismatch": ("The output differed from a fresh compile. Use the ordinary build.",
                 "Результат отличается от независимой компиляции. Используй обычную сборку."),
}
for reason in ("diagnostic", "prefix diagnostic", "compiler failure"):
    HINTS[reason] = ("Read the compiler diagnostic in the build log.",
                     "Посмотри сообщение компилятора в журнале сборки.")


def render(total, rows, ru=False, details=False):
    def word(english, russian):
        return russian if ru else english

    def time(ns):
        return f"{ns/1e9:.3f}" + word(" s", " с")

    def items(d):
        return "   ".join(f"{k} {v}" for k, v in sorted(d.items()))

    title = f"igcc-lab {total['version']}   {total['mode']} -j{total['jobs']}"
    if total["checked"]:
        title += "   --check"
    if total.get("overlap"):
        title += "   --overlap"
    if total.get("guards"):
        title += "   --guards"
    if total.get("keep"):
        title += "   --keep"
    if not total["closed"]:
        title += word("   open or interrupted", "   сессия открыта или прервана")
    yield title
    yield word("Steps ", "Шагов ") + str(total["steps"]) + word("   failed ", "   с ошибкой ") + str(total["failed"])
    yield word("Total ", "Всего ") + time(total["ns"]) + word("   first step ", "   первый шаг ") + time(total["first_ns"])
    if total["subsequent_builds"]:
        yield word("Later successful steps with compiler calls ", "Успешных следующих шагов с компиляцией ") + str(
            total["subsequent_builds"]) + word("   median ", "   медиана ") + time(total["subsequent_median_ns"])
    yield word("Compiler calls ", "Вызовов ") + str(total["launched"]) + word(
        "   accepted ", "   принято ") + str(total["served"]) + word("   reused ", "   повторно ") + str(total["reused"])
    yield word("Verified ", "Сверено ") + str(total["verified"]) + word(
        "   forwarded ", "   передано компилятору ") + str(total["direct"])
    if total.get("guards"):
        yield word("Accepted via #ifndef ", "Принято через #ifndef ") + str(total["special"]["guarded"])
    if total.get("keep"):
        item = total["special"]
        yield word("Selected file, accepted ", "Выбранный файл, принято ") + str(item["retained"]) + word(
            "   reused ", "   повторно ") + str(item["retained_reuse"])
    if total["modes"]:
        yield word("Accepted by mode   ", "Принято по режимам   ") + items(total["modes"])
    if total.get("overlap"):
        stream = total["stream"]
        yield word("Streaming attempts ", "Попыток передать ассемблеру ") + str(stream["attempts"]) + word(
            "   accepted ", "   принято ") + str(stream["accepted"]) + word(
            "   sent data before compiler completion ", "   с передачей до завершения компилятора ") + str(
                stream["before_done"])
        if stream["bytes"]:
            early = format(stream["early_bytes"], ",").replace(",", word(",", " "))
            size = format(stream["bytes"], ",").replace(",", word(",", " "))
            share = f'{stream["early_bytes"]/stream["bytes"]:.1%}'.replace(".", word(".", ","))
            yield word("Sent before completion ", "До окончания компиляции отправлено ") + early + word(
                " of ", " из ") + size + word(" bytes", " байт") + " (" + share + ")"
    if total["reasons"]:
        yield word("Forwarded   ", "Причины передачи   ") + items(total["reasons"])
    if total["different"]:
        yield word("Mismatch   ", "Расхождение   ") + items(total["different"])
        yield word("Keep the original build and inspect the checked step.",
                   "Пользуйся обычной сборкой и проверь шаг с расхождением.")
    elif not total["launched"]:
        yield word("No launcher calls. Check whether there was work and whether the CMake launcher is enabled.",
                   "Запросов не было. Проверь, были ли изменённые файлы и включён ли лаунчер CMake.")
    if total["checked"]:
        yield word("Timings include control compilations. Use a separate run for performance.",
                   "Время включает контрольную компиляцию. Скорость измеряй отдельным запуском.")
    if details:
        for reason in sorted(total["reasons"]):
            if reason in HINTS:
                yield "  " + reason + "   " + word(*HINTS[reason])
        yield word("Step    status    seconds     calls    accepted    reused    verified    direct",
                   "Шаг     статус    секунды    вызовы     принято    повторы    сверено    прямо")
        for i, r in enumerate(rows, 1):
            yield (f"{i:4} {r['status']:9} {r['ns']/1e9:10.3f} {r['launched']:9} {r['served']:11}"
                   f" {r['reused']:9} {r['verified']:11} {r['direct']:9}  " + items(r["reasons"])).rstrip()


def unique(pairs):
    value = dict(pairs)
    check(len(value) == len(pairs))
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--details", action="store_true", help="include one row per step")
    view.add_argument("--json", action="store_true", help="emit totals only, without event IDs or hashes")
    args = parser.parse_args(argv)
    try:
        with args.report.open(encoding="utf-8") as stream:
            total, rows = summarize(json.load(stream, object_pairs_hook=unique))
    except (OSError, ValueError, KeyError, TypeError, RecursionError, OverflowError):
        print("Не удалось прочитать отчёт lab2–lab5. Проверь файл и повтори после завершения шага."
              if args.lang == "ru" else "Invalid or unreadable lab2–lab5 report. Retry after the step completes.",
              file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(total, sort_keys=True, indent=2))
    else:
        print("\n".join(render(total, rows, args.lang == "ru", args.details)))
    return 1 if total["different"] or total["last_status"] else 0


if __name__ == "__main__":
    sys.exit(main())
