#!/usr/bin/env python3
"""Public, read-only timeline for the 16 December 2026 igcc experiments.

Journal text, including argv, is never interpolated into public records.
Only recognised times and catalogue entries describe individual operations.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import re

BUILD = Path(__file__).resolve().parents[2] / "build"
DAY = "2026-12-16"
HOME = "~/igcc-lab/home-001"
INPUTS = "~/igcc-lab/inputs-001"
ARM = "build/native-arm/evidence"

# Trusted descriptions, not shell strings. A command's exit status applies to
# the whole operation, which may continue after a file has been transferred.
OPERATIONS = {
    "home-001": {
        "13:01:03": ("apt-cache", "read", "Проверка среды Debian на ноутбуке",
                     "Смотрим доступные пакеты GCC 14, средства изоляции и свободное место.",
                     [HOME + "/work"]),
        "13:01:57": ("plan.txt", "run", "Подбор зависимостей для сборки GCC",
                     "Проверяем Bubblewrap и рассчитываем план APT для GCC 14, Clang 19, LLVM и mold.",
                     [HOME + "/work/downloads/plan.txt"]),
        "13:02:18": ("first.sha256", "download", "Загрузка пакетов для изолированной среды",
                     "Загружаем набор Debian по списку и записываем контрольные суммы SHA-256.",
                     [HOME + "/work/downloads/debs", HOME + "/work/downloads/first.sha256"]),
        "13:06:49": ("stand-box", "send", "Передача первой версии stand-box",
                     "Скрипт создаёт отдельную среду и запускает установку подготовленных пакетов.",
                     [HOME + "/work/stand-box", HOME + "/work/box"]),
        "13:07:06": ("stand-box-v01", "send", "Передача исправленного stand-box",
                     "Сохраняем предыдущий вариант и повторяем создание среды Debian.",
                     [HOME + "/work/stand-box", HOME + "/work/stand-box-v01"]),
        "13:07:38": ("stand-box-v02", "send", "Обновление stand-box и повтор установки",
                     "Сохраняем второй вариант и корректируем настройки dpkg внутри изолированной среды.",
                     [HOME + "/work/stand-box", HOME + "/work/stand-box-v02"]),
        "13:14:08": ("seed.tar", "send", "Передача архива проекта и учебных исходников",
                     "Распаковываем seed.tar, проверяем SHA-256 учебных файлов и читаем журнал dpkg.",
                     [HOME + "/work/box/build/seed.tar", "/work/seed", "/work/upstream"]),
        "13:14:29": ("dpkg --audit", "read", "Чтение состояния пакетов внутри стенда",
                     "Смотрим результаты аудита dpkg, версии GCC и расположение исходников GCC 14.",
                     [HOME + "/work/stand-box", "/work"]),
        "13:14:49": ("stand-box-v03", "send", "Передача новой версии stand-box для сборки",
                     "Дополняем набор зависимостей из вспомогательной сессии и проверяем комплект GCC.",
                     [HOME + "/work/stand-box", INPUTS + "/work/extra", HOME + "/work/box/incoming/qt"]),
        "13:15:15": ("prepare", "run", "Подготовка исходников GCC для x86-64",
                     "Проверяем Clang и Debian GCC, запускаем подготовку исходников и читаем настройки сборки.",
                     ["/work/seed/tools/build-gcc", "/work/native", "/work/results"]),
        "13:16:22": ("stand-box install", "change", "Установка зависимостей Qt внутри стенда",
                     "Пакеты из локального набора устанавливаются в изолированную среду сборки.",
                     [HOME + "/work/box/incoming/qt", HOME + "/work/stand-box"]),
        "13:20:09": ("igcc-stand-smoke", "test", "Проверка Qt, Eigen и инструментов сборки",
                     "Проверяем версии Qt 5, Eigen, CMake, Ninja, mold, ccache, контрольные суммы GCC и пробную сборку.",
                     ["/work/native/src", "/work/seed/patches/gcc14.sha256"]),
        "13:20:16": ("tools.sha256", "run", "Запуск сборки и обучения GCC на x86-64",
                     "В плане сборки Clang 19, сбор профиля и оптимизация. Две задачи сборки, одна задача ThinLTO.",
                     ["/work/seed/tools/build-gcc", "/work/native", "/work/results"]),
    },
    "inputs-001": {
        "13:08:39": ("qcustomplot", "download", "Загрузка исходников для тестов и зависимостей Qt",
                     "Получаем исходники Ninja, fmt и QCustomPlot, подбираем пакеты Qt 5 и Eigen и считаем SHA-256.",
                     [INPUTS + "/work/upstream", INPUTS + "/work/qt"]),
        "13:13:47": ("libgtest-dev", "download", "Загрузка дополнительных пакетов для тестов",
                     "Дополняем набор зависимостей GoogleTest и пересчитываем контрольные суммы.",
                     [INPUTS + "/work/extra"]),
    },
}


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    dt = dt.astimezone(timezone.utc)
    if dt.date().isoformat() == DAY:
        return int(dt.timestamp())


def event(ts, machine, kind, title, detail, paths, status="info"):
    return dict(ts=ts, machine=machine, kind=kind, title=title,
                detail=detail, paths=paths, status=status)


def read(path):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
            return ""
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def laptop(build):
    for session, plan in OPERATIONS.items():
        folder = HOME if session == "home-001" else INPUTS
        name = "основная" if session == "home-001" else "вспомогательная"
        state = None
        log = build / "amd64/journals" / session / "journal.jsonl"
        for line in read(log).splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue  # a copy may end in the middle of a record
            if not isinstance(row, dict):
                continue
            ts = timestamp(row.get("utc"))
            if ts is None:
                continue
            action = row.get("action")
            clock = datetime.fromtimestamp(ts, timezone.utc).strftime("%H:%M:%S")
            if action == "init":
                yield event(ts, "x86", "change", f"Создана {name} сессия на ноутбуке",
                            "Записаны исходное состояние пакетов и сведения о стенде для последующей сверки.",
                            [folder + "/before.json", folder + "/host.json"], "ok")
            elif action == "audit":
                clean = (row.get("changes") == {} and row.get("pending") == {}
                         and row.get("incomplete_runs") == 0)
                detail = ("По журналу нет отличий в отслеживаемых пакетах и инструментах, "
                          "открытых планов и незавершённых запусков." if clean else
                          "Сверка не подтвердила чистое состояние. Нужен разбор локального журнала.")
                yield event(ts, "x86", "test", f"Аудит стенда, {name} сессия", detail,
                            [folder + "/journal.jsonl"], "ok" if clean else "error")
            elif action == "start":
                state = None
                op = plan.get(clock)
                args = row.get("argv")
                if not op or not isinstance(args, list) or not any(
                        isinstance(arg, str) and op[0] in arg for arg in args):
                    continue
                _, kind, title, detail, paths = op
                state = title, paths
                yield event(ts, "x86", kind, title, detail, paths)
            elif action == "finish" and state:
                title, paths = state
                state = None
                code = row.get("code")
                if type(code) is not int or not -255 <= code <= 255:
                    continue
                detail = ("Команда завершилась успешно." if code == 0 else
                          f"Код завершения всего этапа {code}. Журнал не уточняет место сбоя.")
                title += " · этап завершён" if code == 0 else " · сбой на этапе"
                yield event(ts, "x86", "result", title, detail, paths, "ok" if code == 0 else "error")


# Timestamps in r031.log include the machine's +03:00 offset. Keys below
# are UTC and identify this run only, never a second build with the same name.
ARM_LOG = {
    "09:47:00": ("prepare", "Подготовка исходников GCC на ARM",
                 "Начало сборки igcc 0.3.1 на виртуальной машине Debian."),
    "09:47:11": ("instrument", "Сборка GCC с инструментированием на ARM",
                 "Компилятор собирается со счётчиками для последующего обучения."),
    "09:57:25": ("train", "Запуск обучения компилятора на ARM",
                 "На учебных исходниках собирается профиль выполнения GCC."),
    "09:57:56": ("optimize", "Первый запуск оптимизированной сборки на ARM",
                 "Этот запуск прервался. Время остановки в журнале не указано."),
    "13:12:37": ("optimize", "Возобновление сборки на ARM после остановки",
                 "Восстановлено по журналу. Этап оптимизации запущен повторно с собранным профилем."),
    "13:19:49": ("bolt", "Запуск BOLT на ARM",
                 "Восстановлено по журналу. BOLT оптимизирует расположение машинного кода компилятора."),
    "13:23:33": ("", "Завершение BOLT на ARM",
                 "Восстановлено по журналу и записи времени. Этап завершён с кодом 0."),
}


def virtual_machine(build):
    directory = build / "native-arm/evidence"
    log = read(directory / "r031.log")
    lines = log.splitlines()
    seen = set()
    for index, line in enumerate(lines):
        match = re.search(r"2026-12-16T\d\d:\d\d:\d\d(?:Z|[+-]\d\d:\d\d)", line)
        ts = timestamp(match[0]) if match else None
        if ts is None or ts in seen:
            continue
        clock = datetime.fromtimestamp(ts, timezone.utc).strftime("%H:%M:%S")
        if clock not in ARM_LOG:
            continue
        stage, title, detail = ARM_LOG[clock]
        paths = [ARM + "/r031.log"]
        if stage and (index + 1 >= len(lines) or stage not in lines[index + 1].lower()):
            continue
        if not stage:
            if "Exit status: 0" not in read(directory / "r031-bolt.time"):
                continue
            paths.append(ARM + "/r031-bolt.time")
        seen.add(ts)
        yield event(ts, "arm", "run" if stage else "result", title, detail, paths,
                    "info" if stage else "ok")

    # These three logs contain results but not date stamps. Wall-clock times
    # come from the session chronology, never from a copied file's mtime.
    def restored(clock, kind, title, detail, file, extra=()):
        return event(timestamp(DAY + "T" + clock + "Z"), "arm", kind, title,
                     "Время восстановлено по хронологии сеанса. " + detail,
                     [ARM + "/" + file, *extra], "ok")

    package = "igcc_0.3.1_arm64.deb"
    if package in read(directory / "package031.log"):
        transfers = (
            ("13:17:52", "send", "Сценарии проверки директив препроцессора",
             ["review/directives/cases.py", "review/directives/check.py"]),
            ("13:23:50", "send", "Архив исходников igcc 0.3.1 из Git 890b44d",
             ["build/native031.tar", "package031"]),
            ("13:24:37", "send", "Опытное исправление обработки CR на конце файла",
             ["review/directives/terminal-cr.patch"]),
            ("13:25:34", "send", "Счётчики и патч для подстановки шаблонов C++",
             ["review/substitution/counts.patch", "review/substitution/canonical.patch",
              "review/substitution/count.py"]),
            ("13:25:39", "receive", "Пакет и полный комплект исходников ARM64 с SHA-256",
             ["dist/" + package, "dist/" + package + ".sha256", "dist/igcc_0.3.1_source.tar.gz",
              "dist/igcc_0.3.1_source.tar.gz.sha256"]),
            ("13:26:41", "send", "Эксперименты с кешем и переносами строк",
             ["review/cache/experiment.py", "review/cache/cpp.patch", "review/directives/terminal.py"]),
            ("13:30:40", "receive", "Журналы сборки и проверок пакета на ARM",
             [ARM, ARM + "/tests031.log", ARM + "/upgrade-after.log"]),
        )
        for clock, kind, title, paths in transfers:
            detail = "Передача через общую папку Parallels. Время восстановлено по хронологии сеанса."
            item = event(timestamp(DAY + "T" + clock + "Z"), "arm", kind, title, detail, paths, "ok")
            if "build/native031.tar" in paths:
                item["sha256"] = "24e2e67d7ccd5dae5b1ea71c91022dc9c76d1fdb63e91527fc71a958588e9c9c"
            yield item
        yield restored("13:24:25", "result", "Собран пакет igcc 0.3.1 для ARM64",
                       "В журнале упаковки зафиксирован готовый пакет Debian.",
                       "package031.log", [package])
    if "0.3.1" in read(directory / "upgrade-after.log"):
        yield restored("13:26:16", "change", "Установка igcc 0.3.1 в виртуальной машине",
                       "После обновления проверена версия установленного пакета.",
                       "upgrade-after.log", [package])
    tests = read(directory / "tests031.log")
    if re.search(r"^Ran 33 tests in .*\n\s*OK\s*$", tests, re.M):
        yield restored("13:26:39", "test", "На ARM прошли 33 из 33 тестов",
                       "Проверялась установленная версия igcc в виртуальной машине Debian.",
                       "tests031.log")


def history(build=BUILD):
    return sorted([*laptop(build), *virtual_machine(build)], key=lambda row: row["ts"])


if __name__ == "__main__":
    for row in history():
        print(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
