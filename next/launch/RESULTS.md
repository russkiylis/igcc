# What the lab2 package saves

**With the installed lab2 package, 16 linked sdktool rebuilds took 9.41 s instead of 20.40 s with ig++ exp2. Eight Qt Quick edits took 3.48 s instead of 8.09 s.** Both workloads produced linked executables. [Use lab2](README.md) · [Reports](results/) · [По-русски ↓](#по-русски)

![Clean builds and sequences of edits with the packaged launcher](results-en.svg)

## Two kinds of run

**Normal clean builds.** Four runs per column, in the order AB, BA, BA, AB. Each invocation starts in a freshly configured build tree and terminates after linking. The timer includes the controller and its shutdown.

| Project | ig++ exp2 | igcc-lab | Speedup | Served / all objects |
|---|---:|---:|---:|---:|
| sdktool `-O0 -g0` | 14.14 s | 9.39 s | 1.51× | 17 / 25 |
| Qt Quick `-O3 -g0` | 37.14 s | 18.51 s | 2.01× | 64 / 70 |

**Interactive editing at `-O0 -g0`.** Three sessions per variant, rotating the starting compiler. All 18 clean builds and 216 rebuilds linked the programs. The timer ends when the build returns. Test execution follows separately. Each row reports the median of three elapsed times in seconds. “Edits” covers the complete series after the initial build. “Session” also includes startup, clean build and shutdown. Each column has its own median.

| Project | Compiler | Clean | Edits | Session | Edits vs GCC |
|---|---|---:|---:|---:|---:|
| sdktool · 16 edits | GCC 16.2 | 21.66 | 29.81 | 51.45 | — |
| sdktool · 16 edits | ig++ exp2 | 14.14 | 20.40 | 34.55 | 1.46× |
| sdktool · 16 edits | igcc-lab | 9.36 | 9.41 | 18.80 | 3.17× |
| Qt Quick · 8 edits | GCC 16.2 | 46.99 | 11.75 | 58.75 | — |
| Qt Quick · 8 edits | ig++ exp2 | 31.77 | 8.09 | 39.86 | 1.45× |
| Qt Quick · 8 edits | igcc-lab | 13.42 | 3.48 | 16.94 | 3.38× |

The compiler setup was paid once during each initial build. An interactive session can also start in an up-to-date tree. In that case the first eligible edit pays the setup cost. Timing the second edit alone would miss that cost.

### What we compared

- Debian 13 amd64 on a shared Ryzen 5 3600. Two CPU threads, Ninja `-j2`, mold, Qt 6.8.2, warm filesystem possible. No PCH, unity build, object cache or pre-existing parser. CMake configuration and post-build checks are outside the timer. Moderate timing changes can reflect other work on the machine.
- GCC 16.2 uses a separately built [original GNU C++ engine](../tools/vanilla) selected with `-B`. All columns use the same igcc driver, C++ headers, libraries and linker settings. `ig++` is the [exp2 package](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2). Only lab2 enables the native launcher and keeps parsers. This comparison includes the launcher overhead and the differences in the compiler builds.
- [Qt Creator 16.0.1 sdktool](https://github.com/qt-creator/qt-creator/tree/v16.0.1/src/tools/sdktool) has 25 objects, including two MOC objects, one archive and a program. We changed wording, logging severity and return codes in four files, making [16 distinct edits](../experiments/watch/source_edits.py). Each edit had to change one object, the static library and the executable. We ran `sdktool --help` after every build.
- [64 real Qt Quick controls](../experiments/qml/inputs.json) from Qt Declarative are used in [a separate application](../experiments/qml/CMakeLists.txt) with 70 objects. The timer includes generation of C++, resources and linking. We added and updated a property in Action, Button, CheckBox and ToolButton. A headless program read all 64 resources and checked the hashes against the current QML, instantiated Action and Button and exercised their text properties. Each edit changed the corresponding generated C++ and object.
- We measured from spawning the build command or sending Enter to process exit or the next interactive prompt. The source writes are outside the timer. Every build in a series was compared against the same step in the other variants, including all object bytes, Ninja dependency lists, linked program and application output. Two extra clean builds with `--check` repeated 81 accelerated compilations with exp2. Two checked interactive sessions repeated another 105, including 24 after edits. We compared raw dependency files, objects, diagnostics and exit status. All four checked runs were excluded from timings.

### Where edit time goes

| Series | Compile | Archive | Link | Other | Total |
|---|---:|---:|---:|---:|---:|
| sdktool · 16 edits | 6.25 s | 2.15 s | 0.38 s | 0.63 s | 9.41 s |
| Qt Quick · 8 edits | 2.22 s | — | 0.38 s | 0.88 s | 3.48 s |

The table uses the series with the middle total edit time for each workload. We grouped multiple outputs of one Ninja command, counted simultaneous commands of the same kind once, and separated intervals with different kinds of work. “Other” combines generators, mixed intervals, gaps and the time outside Ninja. Millisecond rounding affects the split. The link column includes the full Ninja link command. The compile column includes the launcher and assembler.

**Scope.** These examples have many matching includes. The archived [8,691-command Qt build](../results/qt6/) used ordinary igcc. Its measurements are separate. Generated files, flags and target dependencies determine where a parser can be reused. Earlier [QML](../experiments/qml/) and [C++ edit](../experiments/watch/) experiments used custom controllers. Those measurements belong to their respective versions.

## Correctness checks and reproduction

The [language test](languages.py) runs linked C and C++ programs in 32 configurations. It covers all 28 ISO and GNU spellings from GCC 16.2 `c.opt`, the default mode, `-ansi`, repeated standard switches and the long option. It checks the reported dialect, selected features, objects, dependencies, link and execution. The [clock test](test_clock.py) exercises all three date and time builtins in headers and bodies at two fixed build times. The [interactive smoke test](smoke.py) includes a new shadowing header, a deliberate compile error and a successful recovery. These fixtures cannot establish compatibility with all C++ programs.

We built again from the distributed source archive in a clean directory. All six transformed GCC files and the native launcher were byte-identical. The rebuilt cc1plus and deb have different hashes. Both binaries contain their own build paths and BOLT invocation. We also found differences in executable sections. The seven-step smoke test and six-source demo passed with both builds. [Hashes and reports](results/)

From the repository root, verify the reports offline using Python 3.11 or newer. To verify the downloads, place both lab2 assets and both checksum files in the same directory.

~~~sh
python3 -B next/launch/test_routes.py
python3 -B next/launch/test_evidence.py
python3 -B next/launch/test_database.py
python3 -B next/launch/audit.py
python3 -B next/launch/chart.py
python3 -B next/launch/artifacts.py "$DOWNLOADS"
~~~

For new measurements install both packages in a separate Debian 13 amd64 environment. Use Qt 6.8.2 development tools including QML, Quick and Quick Controls, CMake, Ninja and mold. Set `GCC_SRC` to GCC 16.2 sources and `PLAIN` to the directory containing the original control `cc1plus`. Set `CREATOR` to the pinned Qt Creator v16.0.1 source archive, `QT_GIT` to the [pinned bare qtdeclarative repository](../review/QT-GROUPS.md#reproduce) and `OUT` to a new results directory. Commands verify the input hashes. The project tests create disposable temporary trees.

~~~sh
mkdir "$OUT"
p=next/launch
python3 -B next/experiments/qml/inputs.py --git "$QT_GIT" --extract "$OUT/controls"
python3 -B "$p/smoke.py"
python3 -B "$p/test_client.py" --client /usr/bin/igcc-lab-launch
python3 -B "$p/test_clock.py" "$OUT/clock.json.gz"
python3 -B "$p/languages.py" "$GCC_SRC" "$OUT/languages.json.gz"
for mode in balanced checked
do
  python3 -B "$p/projects.py" sdktool "$CREATOR" "$OUT/sdk-$mode.json.gz" --mode "$mode"
  python3 -B "$p/projects.py" controls "$OUT/controls" "$OUT/qml-$mode.json.gz" --mode "$mode" --level 3
done
python3 -B "$p/edits.py" sdktool "$CREATOR" "$OUT/edits-sdktool.json.gz" --mode balanced --plain "$PLAIN"
python3 -B "$p/edits.py" controls "$OUT/controls" "$OUT/edits-controls.json.gz" --mode balanced --plain "$PLAIN"
python3 -B "$p/edits.py" sdktool "$CREATOR" "$OUT/verify-sdktool.json.gz" --mode checked
python3 -B "$p/edits.py" controls "$OUT/controls" "$OUT/verify-controls.json.gz" --mode checked
~~~

## По-русски

**С установленным lab2 серия из 16 пересборок sdktool с линковкой заняла 9,41 с вместо 20,40 с у ig++ exp2. Восемь правок Qt Quick заняли 3,48 с вместо 8,09 с.** В обоих случаях мы получили работающие программы. [Запуск у себя](README.md#по-русски) · [Результаты прогонов](results/)

![Чистые сборки и серии правок с установленным lab2](results-ru.svg)

### Два вида замеров

**Обычная чистая сборка.** Четыре запуска каждого варианта. Порядок в парах — AB, BA, BA, AB. К каждому запуску CMake готовит новую папку сборки. Время учитывает запуск и завершение контроллера, компиляцию и линковку.

| Проект | ig++ exp2 | igcc-lab | Ускорение | Ускорено / всего объектов |
|---|---:|---:|---:|---:|
| sdktool `-O0 -g0` | 14,14 с | 9,39 с | 1,51× | 17 / 25 |
| Qt Quick `-O3 -g0` | 37,14 с | 18,51 с | 2,01× | 64 / 70 |

**Интерактивная работа с `-O0 -g0`.** Каждый вариант трижды прошёл всю серию. За 18 чистых сборок и 216 пересборок всякий раз получили программу после линковки. Запуск программы для проверки выполняли за пределами таймера. Первым в каждом круге стартовал другой компилятор. В таблице указаны медианы в секундах. В столбце «Правки» учтены все пересборки после первоначальной сборки. Столбец «Весь сеанс» включает и саму первоначальную сборку, и завершение процессов. Для каждого столбца медиана считалась отдельно.

| Проект | Компилятор | С нуля | Правки | Весь сеанс | Правки к GCC |
|---|---|---:|---:|---:|---:|
| sdktool · 16 правок | GCC 16.2 | 21,66 | 29,81 | 51,45 | — |
| sdktool · 16 правок | ig++ exp2 | 14,14 | 20,40 | 34,55 | 1,46× |
| sdktool · 16 правок | igcc-lab | 9,36 | 9,41 | 18,80 | 3,17× |
| Qt Quick · 8 правок | GCC 16.2 | 46,99 | 11,75 | 58,75 | — |
| Qt Quick · 8 правок | ig++ exp2 | 31,77 | 8,09 | 39,86 | 1,45× |
| Qt Quick · 8 правок | igcc-lab | 13,42 | 3,48 | 16,94 | 3,38× |

При первом запуске мы уже заплатили за разбор заголовков. Если открыть сеанс на собранном проекте, эта работа придётся на первую подходящую правку. Если измерить только вторую правку, эти затраты выпадут из сравнения.

### Что именно собирали и проверяли

- Debian 13 amd64, Ryzen 5 3600, два потока CPU, Ninja `-j2`, mold, Qt 6.8.2. Машиной одновременно можно было пользоваться. Файлы могли оставаться в памяти ОС. Без PCH, unity, кеша объектов и заранее запущенных процессов компилятора. Настройку CMake и сверку результатов вынесли за пределы таймера. Небольшую разницу во времени могла внести посторонняя нагрузка.
- Для GCC 16.2 через `-B` выбирали [отдельно собранный исходный компилятор C++](../tools/vanilla). Драйвер igcc, заголовки и библиотеки C++ и параметры линковщика совпадают. Строка `ig++` относится к [пакету exp2](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2). Включали запускатель и сохраняли разбор только для lab2. В сравнении учтены и накладные расходы запуска, и различия в сборках компилятора.
- В [sdktool из Qt Creator 16.0.1](https://github.com/qt-creator/qt-creator/tree/v16.0.1/src/tools/sdktool) есть 25 объектных файлов, включая два от MOC, статическая библиотека и программа. В четырёх файлах по очереди меняли сообщения, уровень логирования и коды возврата. Всего [16 разных правок](../experiments/watch/source_edits.py). После каждой проверяли, что изменились один объект, библиотека и программа. Запускали `sdktool --help`.
- Из [64 настоящих компонентов Qt Quick](../experiments/qml/inputs.json) собрали [отдельное приложение](../experiments/qml/CMakeLists.txt) с 70 объектными файлами. В таймер вошли генерация C++, подготовка ресурсов и линковка. В Action, Button, CheckBox и ToolButton добавляли свойство и меняли его значение. После каждой правки сравнивали все 64 встроенных ресурса с текущими исходниками. Программа без экрана создавала Action и Button и проверяла работу со свойством текста. Для изменённого компонента сверяли, что обновились сгенерированный C++ и объектный файл.
- Время считали от запуска команды или отправки Enter до её завершения или следующего приглашения. Запись правки на диск в него не входит. На каждом шаге результаты разных вариантов сравнивали между собой. Проверяли байты всех объектных файлов, списки зависимостей Ninja, итоговую программу и её вывод. Во время двух дополнительных чистых сборок с `--check` обычный exp2 повторил 81 ускоренную компиляцию. В двух проверочных сеансах он повторил ещё 105, включая 24 после правок. Сопоставили файлы зависимостей и объекты побайтно, сравнили диагностику и статус завершения. Замеры скорости ведутся отдельно от такой проверки.

### На что уходит время пересборки

| Серия | Компиляция | Архив | Линковка | Прочее | Вся серия |
|---|---:|---:|---:|---:|---:|
| sdktool · 16 правок | 6,25 с | 2,15 с | 0,38 с | 0,63 с | 9,41 с |
| Qt Quick · 8 правок | 2,22 с | — | 0,38 с | 0,88 с | 3,48 с |

Для каждой задачи взяли тот прогон lab2, у которого время всей серии правок оказалось посередине. Если у команды Ninja несколько выходных файлов, считали её один раз. Одновременные задачи одного вида учитывались один раз. В «Прочее» входят генераторы, одновременно работающие задачи разных видов, промежутки и время за пределами Ninja. Есть округление до миллисекунд. Линковка учитывает всю команду Ninja, компиляция включает запускатель и ассемблер.

**Границы результата.** В этих двух примерах много совпадающих заголовков. [Большой Qt с 8 691 командой](../results/qt6/#по-русски) измеряли отдельно с обычным igcc. Польза от сохранённого разбора зависит от флагов, сгенерированных файлов и связей между целями. В ранних опытах с [QML](../experiments/qml/#по-русски) и [правками C++](../experiments/watch/#по-русски) применялись свои программы управления сборкой. Их результаты относятся к тем версиям.

### Проверки и повторение

[Проверка режимов языка](languages.py) собирает и запускает программы на смеси C и C++ в 32 конфигурациях. Это все 28 написаний стандартов ISO и GNU из `c.opt` GCC 16.2, режим по умолчанию, `-ansi`, повторное задание стандарта и длинная форма ключа. Проверяем выбранный диалект, несколько языковых конструкций, объекты, зависимости, линковку и запуск. [Тест времени](test_clock.py) проверяет три встроенных макроса в заголовках и основном файле при двух заданных моментах сборки. В [проверке интерактивного режима](smoke.py) появляются новый заголовок с более высоким приоритетом и намеренная ошибка, после исправления сборка продолжается. Корректность произвольного кода C++ остаётся открытым вопросом.

Мы заново собрали компилятор из прилагаемого архива в чистом каталоге. Все шесть изменённых файлов GCC и нативный запускатель совпали побайтно. У новых cc1plus и deb контрольные суммы отличаются. В двоичных файлах записаны разные пути сборки и команды BOLT. Различия есть и в секциях с машинным кодом. Обе сборки прошли проверку из семи шагов и пример из шести файлов. [Контрольные суммы и отчёты](results/)

[Команды для повторения приведены выше](#correctness-checks-and-reproduction). Запускай из корня репозитория на Python 3.11 или новее. Первый блок сверяет сохранённые данные и файлы релиза в папке `DOWNLOADS`. Для второго нужны установленные пакеты igcc и lab2 в отдельной среде Debian 13 amd64 с Qt 6.8.2, инструментами QML и Quick Controls, CMake, Ninja и mold. В `GCC_SRC` укажи исходники GCC 16.2, в `PLAIN` — каталог с контрольным `cc1plus`. Переменная `CREATOR` указывает на архив Qt Creator v16.0.1, `QT_GIT` — на [репозиторий qtdeclarative без рабочей копии](../review/QT-GROUPS.md#reproduce), `OUT` — на новый каталог. Входные файлы проверяются по контрольным суммам. Тесты создают временные папки для сборок.
