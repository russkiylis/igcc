# Guarded Qt headers across directories

**Try one level of sibling directories within a CMake target first.** This adds 77 candidates and 106 possible parser reuses to the [lab6 plan](../../angles/qt_plans.py) at minimum three. [По-русски](#по-русски)

Each row is a separate scenario for the same 8,691 Qt 6.8.2 commands. Each triple gives **groups / commands in groups / possible reuses**. A parser can serve one job at a time and stays available within its group indefinitely. The [archived Ninja intervals](../../results/qt6/) for ordinary ig++ stay fixed. There is no measurement of compiler acceptance, RAM use or speedup here.

| Rule | Minimum 3 | Minimum 2 |
|---|---:|---:|
| lab6 with guards and angles | 197 / 1,716 / 772 | 415 / 2,152 / 810 |
| Direct angle include in .cpp, identical bytes | 200 / 1,726 / 772 | 428 / 2,182 / 815 |
| Direct angle include, lab6 copyright rule | 201 / 1,729 / 772 | 432 / 2,191 / 817 |
| Combine existing guarded groups only | 184 / 1,716 / 822 | 389 / 2,152 / 879 |
| Guarded, one level of sibling directories | 195 / 1,793 / 878 | 406 / 2,212 / 918 |
| Guarded, all mirrored directories | 198 / 1,812 / 892 | 405 / 2,223 / 929 |

Of 1,333 direct angle candidates, the [notice rule](../notices/) groups 13 at minimum three. All jobs within each group overlap. The [earlier survey](../../review/QT-GROUPS.md) kept source directories fixed.

**Selection.** Keep the exact compiler, working directory, ordered options, sibling suffix (.h or _p.h), lab6 guarded prefix key and literal inner Qt module angle include. Require distinct stems and guard macros, one target and one source root. The subdirectory under the target's .dir must match the source subdirectory exactly. Preserve each existing group whole. At minimum three, 27 mirrored groups cover 302 jobs including 206 previously selected. The 96 additions account for 231,521 ms of summed prior task duration. Merging existing groups alone already adds 50 possible reuses.

**First experiment.** The [test](test_qtmiss.py) pins nine formerly individual jobs starting at zero-based row 107, across six directories with -Og and GNU C++17. Two parsers would suffice for their old intervals. Before benchmarking, compare fresh and resumed object bytes, full depfiles, status, diagnostic paths and ranges in both directions. Test same-named local includes after the split, changed symlinks, missing search hits, guard reads and deliberate errors.

The current [request](../../../compiler/lab5/gcc/cp/parser.cc) carries a basename. Use a validated job ID bound to the exact source and target. Reopen the sibling with its [new search directory](../../../compiler/lab5/libcpp/files.cc), check shared resolution and file identity, rebind line maps and replace the [entire dependency target](../../../compiler/lab5/libcpp/mkdeps.cc). Retain all existing refusal checks. Fall back on any ambiguity.

## Reproduce

From the repository root with Python 3.11 or newer. The final command also requires the [seven local Git repositories](../../review/QT-GROUPS.md#reproduce). The first two run offline using only [numeric equality classes](survey.json), the archived database, plans and intervals. The source replay checks both lab6 selections and recomputes the classes from pinned regular blobs, limited to the first 8,193 bytes per file. No database command runs.

~~~sh
python3 -IB next/experiments/qtmiss/test_qtmiss.py
python3 -IB next/experiments/qtmiss/reach.py
python3 -IB next/experiments/qtmiss/reach.py --git "$trees"
~~~

## По-русски

**Для первого опыта стоит ограничиться соседними каталогами одной цели CMake на глубине один.** При минимуме три в плане станет на 77 команд больше. Число возможных повторов вырастет на 106.

В таблице выше каждая строка — отдельный расчёт для 8 691 команды Qt 6.8.2. В ячейках указаны **группы / команды в группах / возможные повторы**. Расписание взято из прежней сборки обычным ig++. Один парсер обслуживает одну задачу за раз и остаётся в группе до конца. Фактические отказы компилятора, расход памяти и ускорение предстоит измерить.

Из 1 333 исходников с первым включением в угловых скобках правило [копирайтов](../notices/#по-русски) собирает в группы по три и более всего 13 команд. Внутри каждой группы все интервалы пересекаются.

**Условия отбора.** Исходник включает собственный .h или _p.h с защитой от повторного включения. Первое вложенное включение указывает на заголовок модуля Qt в угловых скобках. Совпадают компилятор, рабочая папка, все флаги в исходном порядке, суффикс и ключ префикса lab6. Имена файлов без расширения и макросы защиты в группе уникальны. Для одной цели и одного корня исходников подпапки исходника и объекта под .dir совпадают. Каждая прежняя группа сохраняется целиком.

Если разрешить все совпадающие поддеревья, 27 групп охватят 302 команды. Из них 206 уже были в плане. На 96 дополнительных команд пришлось суммарно 231 521 мс в прежней сборке. Из 120 дополнительных повторов 50 возможны уже при объединении действующих групп.

**Как проверить на компиляторе.** В [тесте](test_qtmiss.py) закреплены девять одиночных команд из шести каталогов, начиная со строки 107 при нумерации с нуля. В прежнем расписании хватило бы двух парсеров. Сегодня запрос передаёт только имя файла. Нужна проверенная привязка номера задания к полным путям исходника и цели, повторный поиск собственного заголовка в новой папке, сверка общего заголовка и путей поиска, обновление карт строк и всей цели -MT. При сомнении нужна обычная компиляция.

До замеров стоит сравнить в обоих направлениях объекты, файлы зависимостей, статус, пути и диапазоны диагностики. Нужны случаи с одноимёнными локальными включениями после границы, сменой символьных ссылок, пропавшими заголовками, чтением защитных макросов и намеренными ошибками. [Первые две команды](#reproduce) проверяют расчёт без Git. Третья заново читает локальные исходники и сверяет оба плана lab6.
