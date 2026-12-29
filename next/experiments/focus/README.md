# Edit one C++ file in a CMake project

> **For new projects use [igcc-lab edit](../../editor/).** It includes the single-file mode, can keep several files open and fixes [an issue with changed header links](../search/). The lab2 scripts below reproduce the original experiment.

**Twelve edits of `main.cpp`, including all twelve links, took 9.26 s instead of 17.11 s with ig++ exp2.** With debug information the totals were 12.15 s and 20.31 s. A single edit cost more than exp2. By the second edit the time saved had covered startup in both tests. [По-русски ↓](#по-русски)

![First edit, next eleven and total with and without debug information](focus-en.svg)

[focus.py](focus.py) is an experiment you can try with the existing [lab2 companion](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab2). It keeps the declarations at the top of **one file** in a compiler process. The file can have its own set of headers. A fresh child reads your new code on every rebuild. Closing the session releases the state. The script is separate from the Debian packages and does not change the ordinary compiler.

## Try a checked session

1. Use a trusted local project on Debian 13 amd64. [Install exp2 and lab2, then configure CMake and Ninja](../../../docs/QUICKSTART.md#faster-rebuilds-with-igcc-lab). Use `/usr/bin/ig++`, `-DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/igcc-lab-launch` and `-DCMAKE_EXPORT_COMPILE_COMMANDS=ON`. Debug builds can use `-DCMAKE_BUILD_TYPE=Debug` here. Keep other project settings the same. PCH, unity builds and LTO are outside this experiment.
2. Save [the script](focus.py) as `focus.py`. From your project root, substitute the correct script and source paths below. Pick one regular `.cpp` outside the build directory with a unique command and output. Its first lines should be ordinary `#include "local.h"` or `#include <QtCore/QDir>` directives. Blank lines and simple `//` comments can be interspersed.
3. Build the project once. The session also works in an up-to-date build directory.

```sh
cmake --build out/live --parallel 2
IGCC_CACHE=0 IGCC_PIPE=0 /usr/bin/python3 -IB ./focus.py out/live \
  --file "$PWD/src/main.cpp" -j2 --check --verbose --report out/first-check.json
```

Save an edit below the includes. Press **Enter** and wait for the next prompt. Repeat, then exit with **q** and run your usual tests. Use **r** followed by Enter to discard the current parser and rebuild. Do not edit files during a build. Use one build process per tree. The other translation units use the original compiler.

- `served` counts accepted uses, `reused` counts builds using an existing parser and `verified` counts successful comparisons. Expect zero work if the tree is up to date. If rebuilding the selected file still gives zero, check the launcher, flags and leading includes. A missing or ambiguous command may stop the experiment before a build.
- `--check` recompiles accepted work directly to compare object bytes, depfiles, diagnostics and exit status. A mismatch gives a failed session and a direct build. Warnings, errors, changes to include lookup or time-dependent macros can also trigger direct compilation. Read the compiler's normal output for full diagnostics. The local report carries counters, durations and hashes. Use a **new** report path every time.
- To measure, repeat without `--check` after verifying the result. Include the first edit and shutdown. Compare with the same changes in an independent build without a launcher. [Timing instructions](../../../docs/QUICKSTART.md). Exit the controller to return to ordinary builds. The script installs no service.

## What ran

The [sdktool experiment](timing_focus.py) uses the original Qt Creator 16.0.1 project. Each edit changes a different version of its help text. Each new executable has to print the new wording. The checked run also checks the selected object against a second compile. All variants match on all 25 objects, their recorded dependencies, library, binary and help output for the same input paths. We compare the section tables too. The ordinary lab2 grouping accepts 17 sources without debug information, **excluding** this `main.cpp`.

**Threaded code with automatic MOC generation.** [A second experiment](qt_tasks.py) builds the upstream [QtConcurrent task tests](https://github.com/qt/qtbase/blob/f1136de66638060b8a1ab9bc0cdf1a91dcb5ec01/tests/auto/concurrent/qtconcurrenttask/tst_qtconcurrenttask.cpp) in a two-object CMake project at `-Og -g`. Six cumulative changes exercise a QString method, a lambda, task priority, a parameter pack, an atomic update and a new test slot. The MOC file must change on the sixth edit. The new slot must run.

| Six changes including generation and linking | First edit | Next five combined | Total with shutdown |
|---|---:|---:|---:|
| GCC 16.2 | 3.36 s | 16.84 s | 20.20 s |
| ig++ exp2 | 2.35 s | 11.76 s | 14.11 s |
| focus | 2.77 s | 6.91 s | 9.72 s |

In 70 runs of the test executable, QtTest reported 920 passes, including initialization and cleanup. There were ten builds of the original file, then six changes each. One of the ten sessions performed an additional direct compile per edit, outside the timed comparison. At the same paths the objects, MOC output, debug section tables, dependencies, and executables matched. These results cover the task test program only.

### Method and boundaries

- Debian 13 amd64, Ryzen 5 3600, Qt 6.8.2, Ninja with two jobs and mold. The machine can have other work and filesystem caches can be warm. No PCH, unity build or reuse of an earlier object for the edited file. Unchanged targets stay built. Each of three rounds rotates [the order](../../launch/edits.py) of a separately built GNU GCC 16.2 C++ engine selected with `-B`, exp2 and focus. All use the same igcc driver, standard headers and link settings. This measures the whole setup, including different engine builds.
- Configuration and the initial project build are outside the clock. The first actual edit includes starting the controller and parsing the headers. All changes include CMake, Ninja, assembly and linking, plus any automatic Qt generation. The session total includes shutdown. Checks, test execution and typing time are separate. Figures show medians of three sessions. The middle column takes the mean of edits 2–12 within each session, then the median of those means.
- The [debug test](debug_modes.py) deliberately drops the debug flags when assembling in a control run. With DWARF 4 this changed `.debug_line` and its relocations in all three examples. Passing the ordered flags back to the driver fixed those differences. The full test matches 39/39 objects, dependencies, section hashes and executables. Accepted debug options are `-g0`, `-g`, `-g1`, `-g2`, `-g3`, `-ggdb`, `-gdwarf-4` and `-gdwarf-5`. Split DWARF is outside the test. [Eleven more steps](edges.py) exercise a new overriding header, a changed prefix, a time macro, a failed compile, recovery and a no-op.
- The [Qt source survey](coverage.py) found **3,710 of 4,351** regular C++ commands matching the static filter. 3,286 had multiple includes. The scan substitutes only the driver and considers the first 8 KiB of source. The 3,710 commands account for 64.30% of the sum of igcc task intervals in the archived 8,691-command build. This says how common the source layout is. A real parser can still decline it. The percentage cannot predict savings on a clean build.

## Reproduce

Run these checks in the repository root. They use recorded data and do not compile the project.

```sh
p=next/experiments/focus
python3 -B "$p/test_focus.py"
python3 -B "$p/test_evidence.py"
python3 -B "$p/debug_modes.py"
python3 -B "$p/verify_focus.py"
python3 -B "$p/verify_tasks.py"
python3 -B "$p/chart_focus.py"
python3 -B "$p/coverage.py"
```

For fresh runs use the [lab2 measurement environment](../../launch/RESULTS.md), including Qt Test and Concurrent. Set `CREATOR` to the pinned Creator tarball, `PLAIN` to the directory containing the original GNU `cc1plus`, `TREES` to the [seven bare Qt repositories](../../review/QT-GROUPS.md#reproduce) and `OUT` to a new directory. These commands also rederive the changes from the two upstream sources and compare them with the published records. New elapsed times will vary.

```sh
p=next/experiments/focus
mkdir "$OUT"
src="$OUT/tst_qtconcurrenttask.cpp"
git --git-dir "$TREES/qtbase.git" show \
  f1136de66638060b8a1ab9bc0cdf1a91dcb5ec01:tests/auto/concurrent/qtconcurrenttask/tst_qtconcurrenttask.cpp > "$src"
python3 -B "$p/coverage.py" --git "$TREES"
python3 -B "$p/verify_focus.py" --creator "$CREATOR"
python3 -B "$p/verify_tasks.py" --source "$src"
for mode in balanced checked
do
  for profile in lean debug
  do
    python3 -B "$p/timing_focus.py" "$CREATOR" "$OUT/$profile-$mode.json.gz" \
      --mode "$mode" --profile "$profile" --plain "$PLAIN"
  done
  python3 -B "$p/qt_tasks.py" "$src" "$OUT/tasks-$mode.json.gz" --mode "$mode" --plain "$PLAIN"
done
python3 -B "$p/debug_modes.py" --run "$OUT/debug.json.gz"
python3 -B "$p/edges.py" "$OUT/edges.json.gz"
```

## По-русски

> **Для нового проекта используй [igcc-lab edit](../../editor/#по-русски).** В lab3 можно править несколько файлов в одной сессии. Мы также [исправили ошибку при смене ссылок на заголовки](../search/). Ниже осталась инструкция для повторения эксперимента на lab2.

**Когда ты много раз правишь один `.cpp`, его собственные заголовки можно оставить в памяти.** У `main.cpp` из sdktool нет подходящей группы похожих файлов, и обычный lab2 его пропускает. В этом опыте на 12 правок уже собранного проекта с линковкой ушло 9,26 с вместо 17,11 с у ig++ exp2. С отладочной информацией получилось 12,15 с вместо 20,31 с. Первая правка в обоих случаях дольше, чем у exp2. Со второй выигрыш уже перекрывал затраты на запуск.

![Время первой пересборки, следующих одиннадцати и полного сеанса](focus-ru.svg)

### Как попробовать на своём проекте

Понадобится знакомый локальный проект на Debian 13 amd64. [Установи exp2 и lab2 и настрой CMake с Ninja по инструкции](../../../docs/QUICKSTART.md#быстрая-пересборка-с-igcc-lab). Здесь можно выбрать и `-DCMAKE_BUILD_TYPE=Debug`. Оставь `/usr/bin/ig++`, `-DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/igcc-lab-launch` и `-DCMAKE_EXPORT_COMPILE_COMMANDS=ON`. Для этого опыта отключи PCH, unity и LTO.

1. Отдельно сохрани [focus.py](focus.py). В пакет lab2 скрипт не входит.
2. Выбери один обычный `.cpp` за пределами каталога сборки. В `compile_commands.json` у него должна быть одна команда с уникальным выходным файлом. Подходящее начало файла — несколько строк вида `#include "local.h"` и `#include <QtCore/QDir>`. Между ними можно оставлять пустые строки и простые комментарии `//`.
3. В терминале из корня проекта подставь пути к скрипту и своему файлу. Можно начать с уже собранного проекта.

```sh
cmake --build out/live --parallel 2
IGCC_CACHE=0 IGCC_PIPE=0 /usr/bin/python3 -IB ./focus.py out/live \
  --file "$PWD/src/main.cpp" -j2 --check --verbose --report out/first-check.json
```

Сохрани правку ниже заголовков и нажми **Enter**. Дождись следующего приглашения. Повтори несколько раз, затем выйди через **q** и проверь программу своими тестами. **r** и Enter сбрасывают состояние и запускают сборку. Пока идёт сборка, файлы менять нельзя. Не запускай в том же каталоге вторую сборку из IDE. Для остальных исходников работает обычный компилятор.

* `served` показывает, сколько запросов принял опытный режим. `reused` считает, сколько раз удалось использовать уже разобранные заголовки. `verified` считает успешные сравнения. Если всё собрано и исходник не менялся, нули ожидаемы. Если нули остаются после правки, проверь настройки запуска, флаги и начало файла. При отсутствии уникальной команды скрипт может остановиться ещё до сборки.
* С `--check` каждый принятый результат проверяется второй компиляцией. Сверяются объектный файл, зависимости, сообщения и код возврата. При расхождении сессия сообщает об ошибке, для сборки используется обычный компилятор. Предупреждение, ошибка, изменение поиска заголовков или макрос времени тоже могут вернуть файл обычному компилятору. Полный текст ошибки смотри в терминале. В локальном отчёте остаются счётчики, время и хеши.
* Для замера после проверок убери `--check` и укажи новое имя отчёта. Включи в замер первую правку и выход. В другой папке сборки повтори те же изменения без launcher. [Как замерять время](../../../docs/QUICKSTART.md#замеры-и-графики). При выходе из сессии память освобождается. Скрипт не устанавливает никаких служб.

### Что именно проверили

В [sdktool из Qt Creator 16.0.1](timing_focus.py) двенадцать раз меняли текст справки, собирали и проверяли вывод каждого нового исполняемого файла. Для одинаковых путей и версий исходника сверили 25 объектов, их зависимости, библиотеку, программу и справку. Отдельно сверили таблицы секций и провели сеансы с контрольной компиляцией.

[Во втором опыте](qt_tasks.py) взяли [настоящие тесты QtConcurrent](https://github.com/qt/qtbase/blob/f1136de66638060b8a1ab9bc0cdf1a91dcb5ec01/tests/auto/concurrent/qtconcurrenttask/tst_qtconcurrenttask.cpp) и собрали их с `-Og -g` в небольшом проекте с AUTOMOC. Последовательно меняли вызов метода QString, лямбду, число задач с приоритетами, набор аргументов шаблона, работу с атомарной переменной и добавляли новый слот. На шестой правке проверили, что файл `.moc` изменился, а новый тест действительно выполнился.

| Шесть правок с генерацией и линковкой | Первая | Остальные пять вместе | Всего с выходом |
|---|---:|---:|---:|
| GCC 16.2 | 3,36 с | 16,84 с | 20,20 с |
| ig++ exp2 | 2,35 с | 11,76 с | 14,11 с |
| focus | 2,77 с | 6,91 с | 9,72 с |

В десяти сеансах запустили исходную программу и по шесть изменённых версий. Всего 70 запусков, QtTest сообщил о 920 успешных проверках с учётом инициализации и завершения. Один сеанс с дополнительной компиляцией каждой правки вынесен за пределы таблицы. На одинаковых путях совпали объекты, результаты moc, таблицы отладочных секций, зависимости и исполняемые файлы. Эти цифры относятся только к тестовой программе.

Условия для обоих проектов одинаковые. Debian 13 amd64, Ryzen 5 3600, Qt 6.8.2, два потока Ninja и mold. На компьютере возможна другая работа, файлы могли оставаться в памяти ОС. Каждый вариант прошёл три сеанса с чередованием порядка. У всех одинаковые драйвер igcc, стандартные заголовки и настройки линковки. В колонке GCC выбрали отдельно собранный исходный компилятор C++ GNU 16.2 через `-B`. В остальных колонках работали exp2 и компилятор из lab2 со скриптом.

Настройка проекта и первая полная сборка идут до замера. Первая реальная правка включает запуск и разбор заголовков. Время каждой правки включает CMake, Ninja, ассемблер, линковку и нужные шаги генерации Qt. Полное время включает выход. Ввод текста и отдельные проверки вынесены за пределы замеров. На графике показаны медианы трёх сеансов. В середине для каждого сеанса сначала усреднены правки со второй по двенадцатую.

**Что было с отладкой.** При запуске ассемблера отдельно терялся выбор DWARF 4. В трёх контрольных случаях отличались `.debug_line` и записи её перемещений. Теперь скрипт передаёт флаги драйверу в исходном порядке. [Совпали все 39 сравнений](debug_modes.py) объектов, зависимостей, секций и программ. Поддержаны `-g0`, `-g`, `-g1`, `-g2`, `-g3`, `-ggdb`, `-gdwarf-4`, `-gdwarf-5`. Разделённый DWARF не проверяли. [Ещё 11 шагов](edges.py) охватывают появление заголовка с более высоким приоритетом, смену начала исходника, макрос времени, ошибку, исправление и запуск без изменений.

**Где ещё это может пригодиться.** В [архивном плане Qt](coverage.py) статическую проверку прошли 3 710 из 4 351 команды сборки обычных файлов C++. В 3 286 случаях подряд подключено несколько заголовков. Для проверки заменили только имя драйвера и прочитали первые 8 КиБ каждого файла. На эти 3 710 команд пришлось 64,30% суммы интервалов компиляции igcc во всей сборке из 8 691 команды. Это оценка распространённости подходящей структуры файлов. При реальном запуске компилятор может отказаться от повторного использования. По доле нельзя вычислить ускорение чистой сборки.

В [разделе воспроизведения](#reproduce) первый блок команд проверяет сохранённые измерения без сети. Второй восстанавливает правки из точных версий Qt и Qt Creator и запускает новые сборки в отдельной папке.
