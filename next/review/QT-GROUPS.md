# Where could a shared parse help in Qt?

**Files generated from QML are worth trying.** In the archived [Qt build](../results/qt6/), 1,092 such commands fall into 103 groups with identical switches and directories. [The first experiment](../experiments/qml/) checks 64 of them using real QML and Qt’s CMake tools. [По-русски ↓](#по-русски)

| Static filter | Commands | Groups | Beyond first¹ | Share of igcc task time² |
|---|---:|---:|---:|---:|
| Quoted first include, current lab syntax and flags | 134 | 63 | 71 | 1.62% |
| Also accept three hardening flags | 247 | 112 | 135 | 4.06% |
| Exact bytes through first quoted include, wider syntax | 256 | 116 | 140 | 4.15% |
| Exact bytes through first angle include, wider syntax | 30 | 13 | 17 | 0.53% |
| QML-generated C++, common command and directory only | 1,092 | 103 | 989 | 10.07% |

¹ Each row is a separate scenario. Within a row, larger groups take precedence and a file is counted once. Only the first two filters look inside neighboring private headers. These are static estimates. They do not check every file property, generated include or parser restriction. The wider syntax rows ignore the lab flag allowlist. All five rows keep the full original switch list, working directory and source directory in the grouping key. The second row accepts `-fstack-clash-protection`, `-fcf-protection=full` and `-ftrivial-auto-var-init=pattern` for grouping only.

² Sum of the selected Ninja intervals divided by the sum over **all 8,691 compile commands** for the same compiler. Parallel jobs overlap. This measures neither elapsed build time nor the fraction that can be saved. The last row could contain different headers. Timing the generated files is a separate experiment.

### What if the private header has an include guard?

In **1,062** of the recorded commands, a file such as `a.cpp` starts by including its own `a.h`. That header starts with `#ifndef A_H`, `#define A_H` and a literal include. The [guard survey](qt_guards.py) allows the same hardening flags as the second row above. Each row below requires at least three distinct files per group.

| Match within the same flags and directories | Groups | Files | Files after two starts per group | Their share of task time |
|---|---:|---:|---:|---:|
| Same next include spelling | 44 | 328 | 240 | 3.73% |
| Also match comments and blank lines | 38 | 230 | 154 | 2.44% |
| Also match both offsets and guard length | 11 | 37 | 15 | 0.22% |

The last two columns set aside the two earliest starts of each group in the recorded igcc build. They describe how much work a two-worker scheme might encounter after setup. The remaining jobs would still need code generation and their own source parsed.

Even equal lengths do not make a snapshot valid. For example, a common header could use `#if defined(A_H)` to select a different type. Swapping the macro after reading it is too late. This study changes no compiler behavior. We prioritized [holding one file’s own includes between edits](../experiments/focus/) and measuring generated QML files instead.

## Reproduce

Run `python3 -B next/review/qt_groups.py` offline to recheck the accounting from [recorded groups](qt-groups.json). The script matches all output names in the [archived database](../../releases/0.4.0/github/plans/real-gcc/compile_commands.json.xz) and [three measured runs](../results/qt6/ryzen/intervals.json.gz). It recomputes the command-only QML grouping. It never executes commands from the database.

For a full source check, point `--git DIR` at seven bare repositories named `<module>.git` with the exact `src/` revisions in the [source manifest](../../bench/github/sources.json). For instance, with a fresh temporary directory:

```sh
trees=$(mktemp -d)
python3 -B - "$trees" <<'PY'
import json, pathlib, subprocess, sys
for entry in json.loads(pathlib.Path("bench/github/sources.json").read_text()):
    if entry["dest"].startswith("src/"):
        name = entry["dest"].split("/")[1]
        path = pathlib.Path(sys.argv[1]) / (name + ".git")
        subprocess.run(["git", "init", "--bare", "--quiet", path], check=True)
        subprocess.run(["git", "--git-dir", path, "-c", "fetch.fsckObjects=true",
                        "fetch", "--no-tags", "--depth=1",
                        f"https://github.com/qt/{name}.git", entry["commit"]], check=True)
PY
python3 -B next/review/qt_groups.py --git "$trees"
python3 -B next/review/qt_guards.py --git "$trees"
```

The scan reads regular blobs for all 4,351 named `.cpp` sources and adjacent `.h` files, checks their combined fingerprint and regenerates the group memberships in memory.

Run `python3 -B next/review/qt_guards.py` without repositories to recompute the groups from [the recorded include pairs](qt-guards.json.gz). A source check also derives the pairs from the archived revisions.

## По-русски

У Qt есть большой класс похожих файлов, которых ещё нет в исходниках при клонировании. Для 1 168 файлов C++, полученных из QML, нашлось 103 группы по два файла и больше. В них попали **1 092 команды**. У них совпадают флаги, рабочий каталог и папка с исходником. Для 64 из них [уже проверили общий заголовок и собрали отдельное приложение](../experiments/qml/#по-русски) с генерацией кода и линковкой.

Для сравнения, на обычных исходниках текущий синтаксис lab и список разрешённых флагов дают 134 кандидата. Три дополнительных флага защиты расширяют выборку до 247. Мы сохранили их в ключе группировки. Параметры самой сборки не менялись.

Доли в таблице показывают, сколько времени в сумме заняли команды компиляции с igcc. Параллельные команды пересекаются, а у каждого файла останется собственная работа. **Из 10,07% нельзя вывести ускорение полной сборки.** Строки описывают отдельные сценарии и могут пересекаться.

### Что дают заголовки с защитой от повторного включения

В 1 062 случаях файл вроде `a.cpp` первым делом подключает свой `a.h`, а тот начинается с `#ifndef A_H`, `#define A_H` и следующего подключения. Мы сравнили файлы в одной папке, с одинаковыми флагами и рабочим каталогом. Брали группы от трёх файлов. Для двух рабочих процессов отдельно посчитали всё, что стартовало после первых двух файлов каждой группы в записанной сборке.

* Одинаковая запись следующего `#include` встречается в 44 группах из 328 файлов. После первых двух на группу остаются 240 файлов, на которые пришлось 3,73% суммы интервалов всех 8 691 команд.
* Если должны совпадать и комментарии с пустыми строками, остаётся 154 файла из 230 и 2,44% суммы интервалов.
* Если ещё потребовать одинаковых смещений и длины имени макроса, остаётся 15 файлов из 37 и 0,22% суммы интервалов.

Общий заголовок может проверить `#if defined(A_H)` и выбрать другой тип. После разбора менять имя макроса уже поздно. Даже при полном совпадении размеров пришлось бы проверять все такие обращения, а затем компилировать оставшуюся часть каждого файла. Эту идею пока отложили. Для правок проверяем [повторный разбор одного файла](../experiments/focus/#по-русски).

Проверить подсчёт по сохранённым парам можно командой `python3 -B next/review/qt_guards.py`. При запуске с `--git` скрипт также проверит, что пары получены из нужных версий исходников.

Быстрая проверка без сети — `python3 -B next/review/qt_groups.py`. Команды выше повторяют анализ по точным ревизиям семи модулей Qt и сверяют все группы, включая содержимое исходников.
