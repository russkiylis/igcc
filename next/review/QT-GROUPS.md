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
```

The scan reads regular blobs for all 4,351 named `.cpp` sources and adjacent `.h` files, checks their combined fingerprint and regenerates the group memberships in memory.

## По-русски

У Qt есть большой класс похожих файлов, которых ещё нет в исходниках при клонировании. Для 1 168 файлов C++, полученных из QML, нашлось 103 группы по два файла и больше. В них попали **1 092 команды**. У них совпадают флаги, рабочий каталог и папка с исходником. Для 64 из них [уже проверили общий заголовок и собрали отдельное приложение](../experiments/qml/#по-русски) с генерацией кода и линковкой.

Для сравнения, на обычных исходниках текущий синтаксис lab и список разрешённых флагов дают 134 кандидата. Три дополнительных флага защиты расширяют выборку до 247. Мы сохранили их в ключе группировки. Параметры самой сборки не менялись.

Доли в таблице показывают, сколько времени в сумме заняли команды компиляции с igcc. Параллельные команды пересекаются, а у каждого файла останется собственная работа. **Из 10,07% нельзя вывести ускорение полной сборки.** Строки описывают отдельные сценарии и могут пересекаться.

Быстрая проверка без сети — `python3 -B next/review/qt_groups.py`. Команды выше повторяют анализ по точным ревизиям семи модулей Qt и сверяют все группы, включая содержимое исходников.
