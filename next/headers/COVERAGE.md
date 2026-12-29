# How much of a large Qt project can share a C++ parse?

**1,716 out of 8,691 commands could join a group with lab5 and `--guards`.** The same input gave 891 with lab4. We ran the two planners and checked the new `igcc-lab-plan` command against their decisions. [По-русски](#по-русски) · [Data](results/coverage.json) · [Command output](results/preflight.json)

| Selected by the planner | Groups | C++ files in groups | Share of earlier ig++ task time |
|---|---:|---:|---:|
| lab4 | 75 | 891 | 8.985% |
| lab5 | 97 | 1,089 | 10.788% |
| lab5 with `--guards` | 197 | 1,716 | 22.367% |

These are **possible matches** in the recorded Qt 6.8.2 project. Each group needs at least three files with matching command options and directories. The actual build can still refuse to share. We read up to 8,193 bytes of selected files and sibling headers at the [recorded revisions](../review/QT-GROUPS.md). Generated QML files are identified by their paths. Their real text becomes available during a build.

* Recognizing subdirectories under `.rcc/qmlcache` adds 198 QML files. The resulting 1,032 QML entries account for 9.567% of earlier ig++ work.
* `--guards` selects 630 files with simple guarded headers and leaves 54 literal matches. The groups overlap. For instance, `qlayout.cpp` moves into an eight-file group. Its two previous companions fall below the minimum and become individual candidates.
* 3,026 other source files with initial includes account for another 51.5% of earlier work. Each could reuse its **own** parser for edits. It still has to be compiled once. The session holds only a limited number of parsers at a time.
* The other 3,949 entries include 264 individual candidates without usable initial includes in the sampled bytes and 3,685 commands outside the guarded plan.

The percentage divides the sum of the corresponding Ninja compilation intervals by the sum over all 8,691 compilations from [the original ig++ build](../results/qt6/). Jobs overlap. Group setup, parsing unique code, code generation and assembly still take time. These numbers cannot tell us the elapsed time of a new full build.

## Check your CMake project

Run this on a trusted build directory with a compilation database. If necessary, configure it with `-DCMAKE_EXPORT_COMPILE_COMMANDS=ON`. Omit `--assume-igxx` when the project already uses ig++. Compare both reports.

~~~sh
igcc-lab-plan build --assume-igxx
igcc-lab-plan build --assume-igxx --guards
igcc-lab-plan build --assume-igxx --guards --json > group-counts.json
~~~

The command reads files and does not run commands from the database. The compiler change is simulated in memory. The estimate does not change your CMake cache, turn on sharing or compile the project. See [the setup guide](README.md) for an actual build.

To check the saved evidence, run `python3 -B coverage_qt.py` and `python3 -B check_plan.py` in this directory. To check the file contents too, give each script `--git PATH` with the seven [local Qt trees](../review/QT-GROUPS.md#reproduce).

## По-русски

**На проекте Qt из 8 691 команды lab5 с флагом `--guards` нашёл 1 716 файлов, которые потенциально можно разбирать группами.** На той же базе lab4 нашёл 891. Сравнили два планировщика и отдельно проверили, что новая команда `igcc-lab-plan` выдаёт те же числа.

| Режим | Группы | Файлы в группах | Доля времени задач прежней сборки ig++ |
|---|---:|---:|---:|
| lab4 | 75 | 891 | 8,985% |
| lab5 | 97 | 1 089 | 10,788% |
| lab5 с `--guards` | 197 | 1 716 | 22,367% |

В группу попадают хотя бы три файла с одинаковыми параметрами и совпадающими каталогами. Для этой проверки использовали начало исходников и соседних заголовков Qt 6.8.2, до 8 193 байт каждого. Файлы, которые создаёт генератор QML, распознали по путям. Их содержимое компилятор проверит во время сборки и при необходимости откажется от повторного использования.

* Во вложенных папках `.rcc/qmlcache` нашлось ещё 198 файлов. Всего на 1 032 задания QML приходилось 9,567% прежних затрат времени ig++.
* С флагом `--guards` в группы попали 630 файлов с защитой от повторного включения и 54 файла с одинаковым первым заголовком. Один файл может подходить для двух групп. Например, `qlayout.cpp` переходит в группу из восьми файлов. В прежней остаются два, чего уже не хватает для общего разбора.
* Ещё 3 026 исходников с начальными заголовками занимали 51,5% времени задач. Для них можно попробовать сохранять разбор каждого файла между правками. При сборке с нуля этот разбор всё равно придётся выполнить. Число одновременно сохранённых состояний ограничено.
* Осталось 3 949 команд. В 264 случаях не нашли подходящего начала исходника в доступном фрагменте. Ещё 3 685 не подошли планировщику.

Проценты получились из длительности отдельных компиляций в [старой сборке на ig++](../results/qt6/). Параллельные задания перекрывались по времени. Даже для идеально подобранной группы остаются подготовка, разбор разных частей кода, генерация и ассемблирование. Переносить эти проценты на время полной сборки нельзя.

Для своего проекта выполни команды из примера выше. Добавь `--lang ru` для русского отчёта. Вместо `build` укажи папку, где лежит `compile_commands.json`. Если её нет, при настройке CMake добавь `-DCMAKE_EXPORT_COMPILE_COMMANDS=ON`. Для уже настроенного ig++ убери `--assume-igxx`. Проверка оставляет проект и настройки CMake нетронутыми. Чтобы [провести сборку](README.md#по-русски), нужен отдельный сеанс `igcc-lab edit`.
