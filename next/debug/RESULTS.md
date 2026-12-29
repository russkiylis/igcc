# Debug builds with igcc-lab 0.5.1 lab4

**In Qt Creator’s sdktool, sharing headers in Debug cut a clean build from 16.73 seconds in lab3 to 11.59 seconds in lab4.** The same 25 objects and executable with GNU GCC 16.2 took 25.17 seconds. Twelve different edits to two files, including linking, took 10.90 seconds with lab4 and 28.96 seconds with GCC.

[Install and try it](README.md) · [Reports](results/) · [Verify a download](#verify-or-repeat) · [По-русски](#по-русски)

![Debug builds and rebuilds of sdktool and Qt Quick](debug-en.svg)

### When reuse helps

* **C++ with its own includes.** Eight edits in [the benchmark](../editor/mixed.py) change text in `main.cpp`. The first edit pays for a new parser, since this file has no matching neighbour. Changing a single source within the current session works even without a group. Switching files can evict a parser.
* **C++ with a shared include.** Four edits change the text, logging and return value in `getoperation.cpp`. Its local header starts like other headers in the target. With `-g`, 17 of the 25 initial objects now use the group path. Previously all 25 went through the ordinary compiler. A library edit also updates the archive.
* **Generated C++.** [64 Qt Quick Controls](../experiments/qml/) are compiled into an application with 70 objects. Each of eight edits changes a QML property, compiles two objects and links the program. Lab4 can share a parser for the generated files with `-g`. It does not stream assembly on this path.
* **A Qt test with AUTOMOC.** Six edits from [QtConcurrent](../editor/tasks.py) exercise single-file reuse with optimization and debugging enabled. We counted 920 successful QtTest checks across the nine timed sessions and one separate verification session. These include repeated tests.

### Whole sessions

Each entry is the median elapsed time in seconds from starting a clean build through finishing the edit series and closing the session. The ratio divides GCC time by lab4 time. A dash means that variant was absent. The first plot and the next one show separate medians for each stage, excluding shutdown. Adding them need not give the median of whole sessions.

| Project and flags | GCC 16.2 | ig++ exp2 | lab3 | lab4 | Speedup |
|---|---:|---:|---:|---:|---:|
| Qt Creator sdktool -O0 -g | 54.13 | 35.99 | 28.96 | 22.52 | 2.40× |
| Qt Quick -O0 -g | 66.13 | 46.38 | 46.71 | 22.52 | 2.94× |
| Qt Creator sdktool -O0 -g0 | 47.03 | 30.39 | 17.79 | 17.55 | 2.68× |
| Qt Quick -O0 -g0 | 58.77 | 39.88 | — | 16.93 | 3.47× |
| QtConcurrent -Og -g | 23.52 | 16.43 | — | 11.77 | 2.00× |

**When does a session pay for itself?** On QtConcurrent, starting lab4 and compiling the first version took **2.56 s** against **2.35 s** with plain ig++ and **3.36 s** with GCC. Six edits in that session took **9.18 s** together, compared with **14.08 s** and **20.16 s**. If you only compile this file once, ordinary ig++ is quicker.

![Builds and edits without debug information](lean-en.svg)

`-O0 -g` uses CMake Debug with those flags. `-O0 -g0` uses an empty build type. This can affect Qt definitions. Compare compilers **within each row**. One run starts with no objects or saved parser. File-system caches may be warm. PCH, unity builds and object caches are off.

**Setup.** Debian 13 amd64 on a shared Ryzen 5 3600, two logical CPUs, Qt 6.8.2, Ninja `-j2` and mold. The [GNU compiler](../tools/vanilla) is the unmodified GCC 16.2 C++ frontend selected with `-B`. All variants share the same driver, standard headers, libraries and linker. The ig++ column uses [exp2](../../README.md#install) without a session. Lab3 uses `edit`. Lab4 uses `edit --overlap`. Direct timings include each invocation of `cmake --build`. Interactive timings include startup, project planning and waiting for the next prompt. CMake configuration, writing the edits, time between commands and running the output checks are excluded.

The order rotates across four runs per compiler in each four-way comparison and three per compiler in each three-way comparison. The five rows cover 66 timed sessions and 704 successful links. The host can be busy. Small timing differences are particularly sensitive to that. For context, see [the separate 8,691-command Qt build](../results/qt6/) using ordinary ig++. We have no equivalent full-build lab4 measurement.

### Does starting the assembler early help?

These **16 additional sessions** use one lab4 build and the same revisions of sdktool. We changed just `--overlap`, alternating the order in four pairs per profile. Times are median seconds for the twelve edits. Change is the median of the four within-pair relative differences. Negative means less time. The last column counts pairs where overlap was faster.

| Flags | Serial | Overlap | Change | Wins |
|---|---:|---:|---:|---:|
| -O0 -g | 11.41 | 10.90 | -4.43% | 4/4 |
| -O0 -g0 | 8.43 | 8.17 | -3.06% | 4/4 |

The [assembler](runtime/pipeline.py) can consume early output if a second slot is free. A subsequent job can arrive after it starts. The whole stream must match the completed assembly file. Use the default serial mode on a busy machine. This switch has no effect on clean builds, QML groups or `-j1`.

### Correctness and limits

Within each comparison all variants had to produce the same objects, dependencies, static library where present, linked program and application checks at each revision. Temporary paths can differ between experiments. The separate `--check` runs verified 208 accepted objects against fresh ig++ invocations, including dependency bytes, diagnostics and exit codes. Rejected paths run the configured compiler. A mismatch fails the check even when the fallback succeeds.

The test suite also covers all 28 standard spellings from C++98 to C++26 tested with this GCC, seven debug option combinations, line information, macro time changes, symlink retargeting, errors and recoveries. [Injected failures](faults.py) cover a wrong object, wrong dependency file, stalled or broken transport and changing assembly. [Fallback tests](fallbacks.py) include PCH, LTO, split DWARF, forced includes, saved intermediates, duplicate sources and a different compiler. The `-g3` path stays local to one file. Lab4 needs a trusted project, stable inputs during compilation and an accurate Ninja dependency graph. If Ninja never requests a needed rebuild, the launcher cannot check it.

**From the published source.** We rebuilt the [Debian package](rebuild) with two jobs in a fresh directory. All 116 manifest entries, seven modified compiler sources, profile inputs and the native launcher checked out. 23 of 25 installed files had identical bytes. Only `cc1plus` and its build record differed. The ELF .text sections also differed. The .deb hashes differ. The rebuilt package passed the same smoke, header, language, time, fallback and failure tests. All timing charts use the distributed package.

### Verify or repeat

From a checkout of the release, use Python 3.11 or newer. The first five commands work offline. The last check needs `ar` and a directory containing the four release files.

~~~sh
python3 -B next/debug/test_runtime.py
python3 -B next/debug/test_debug.py
python3 -B next/debug/verify_debug.py
python3 -B next/debug/charts.py
python3 -B next/tools/test_session_report.py
python3 -B next/debug/verify_debug.py --assets "$DOWNLOADS"
~~~

For the timings use a disposable Debian 13 amd64 environment with [the benchmark dependencies](../launch/RESULTS.md), Qt Test, Qt Concurrent and [igcc exp2](../../README.md#install). Place the amd64 packages for lab3 and lab4 in `DOWNLOADS`. Use absolute paths. Set `PLAIN` to the directory with the pristine [GCC 16.2 cc1plus](../tools/vanilla), `CREATOR` to the pinned [Qt Creator archive](../experiments/siblings/), `TREES` to the [bare Qt repositories](../review/QT-GROUPS.md#reproduce) and `OUT` to a fresh working directory. Extract the two lab packages to compare them in the same environment.

~~~sh
set -eu
mkdir -p "$OUT"
for n in 3 4
do
  dpkg-deb -x "$DOWNLOADS/igcc-lab_0.5.1.lab${n}_amd64.deb" "$OUT/lab$n"
done
python3 -B next/experiments/qml/inputs.py --git "$TREES/qtdeclarative.git" --extract "$OUT/controls"
for profile in debug lean
do
  for project in sdktool controls
  do
    input=$CREATOR
    modes="balanced dual checked"
    if [ "$project" = controls ]
    then
      input=$OUT/controls
      modes="balanced checked"
      if [ "$profile" = lean ]
      then
        modes="quick checked"
      fi
    fi
    for mode in $modes
    do
      python3 -B next/debug/builds.py "$project" "$profile" "$input" "$OUT/lab4" \
        "$OUT/$project-$profile-$mode.json.gz" --mode "$mode" --plain "$PLAIN" --previous "$OUT/lab3"
    done
  done
done
~~~

For the following checks install [lab4](README.md#install-and-check) in the disposable environment. Set `GCC_SRC` to the extracted GCC 16.2 source tree.

~~~sh
git --git-dir "$TREES/qtbase.git" show \
  f1136de66638060b8a1ab9bc0cdf1a91dcb5ec01:tests/auto/concurrent/qtconcurrenttask/tst_qtconcurrenttask.cpp \
  > "$OUT/task.cpp"
for mode in balanced checked
do
  python3 -B next/debug/debug_cases.py "$mode" "$OUT/tasks-$mode.json.gz" \
    --source "$OUT/task.cpp" --plain "$PLAIN"
done
igcc-lab demo --pairs 2 --output "$OUT/demo.json"
python3 -B next/debug/debug_cases.py dialects "$OUT/edit-dialects.json.gz"
python3 -B next/launch/languages.py "$GCC_SRC" "$OUT/dialects.json.gz"
python3 -B next/launch/test_clock.py "$OUT/clock.json.gz"
python3 -B next/debug/smoke.py --out "$OUT/smoke.json.gz"
python3 -B next/debug/switches.py --out "$OUT/switches.json.gz"
python3 -B next/debug/fallbacks.py "$OUT/fallbacks.json.gz"
python3 -I -B next/debug/faults.py "$OUT/faults.json.gz"
~~~

## По-русски

**В Debug с общими заголовками сборка sdktool из Qt Creator заняла 11,59 с вместо 16,73 с на lab3.** Обычному GCC 16.2 на те же 25 объектов и программу понадобилось 25,17 с. Двенадцать разных правок в двух файлах с перелинковкой заняли 10,90 с в lab4 и 28,96 с в GCC.

[Установка и первый запуск](README.md#по-русски) · [Замеры](results/) · [Команды для проверки](#verify-or-repeat)

![Сборка в Debug и пересборки sdktool и Qt Quick](debug-ru.svg)

### За счёт чего выиграли

* Восемь раз меняли текст в `main.cpp`. Набор заголовков этого файла отличается от остальных. Первый раз после правки приходится прочитать их заново. Следующие правки могут использовать уже готовое состояние. При переключении между файлами оно иногда вытесняется.
* Четыре раза меняли текст, логирование и код возврата в `getoperation.cpp`. Его заголовок начинается так же, как заголовки соседних файлов. В Debug на первой сборке **17 объектов из 25** теперь используют общий разбор. В lab3 при тех же флагах все 25 собирались обычным компилятором. После правок этой части программы также приходится обновлять статическую библиотеку.
* В [Qt Quick](../experiments/qml/) взяли 64 компонента и собрали приложение из 70 объектов. Каждая из восьми правок свойства QML приводит к двум компиляциям и линковке. В lab4 сгенерированные файлы могут делить заголовки и с `-g`. Ранний запуск ассемблера в этом опыте не используется.
* В [QtConcurrent](../editor/tasks.py) проверили шесть правок одного файла с оптимизацией, отладочной информацией и AUTOMOC. За девять замеров и один контрольный запуск прошло 920 проверок QtTest. Сюда входят повторения.

### От запуска до закрытия

В таблице медианы в секундах за всю сессию. Сюда входит сборка с нуля, все правки и завершение работы. Ускорение считаем относительно GNU GCC 16.2. Прочерк означает, что вариант не участвовал. На диаграммах показаны отдельные медианы без закрытия сессии. Их сумма может отличаться от медианы общего времени.

| Проект и флаги | GCC 16.2 | ig++ exp2 | lab3 | lab4 | Ускорение |
|---|---:|---:|---:|---:|---:|
| Qt Creator sdktool -O0 -g | 54,13 | 35,99 | 28,96 | 22,52 | 2,40× |
| Qt Quick -O0 -g | 66,13 | 46,38 | 46,71 | 22,52 | 2,94× |
| Qt Creator sdktool -O0 -g0 | 47,03 | 30,39 | 17,79 | 17,55 | 2,68× |
| Qt Quick -O0 -g0 | 58,77 | 39,88 | — | 16,93 | 3,47× |
| QtConcurrent -Og -g | 23,52 | 16,43 | — | 11,77 | 2,00× |

**Когда окупается сеанс?** В QtConcurrent на запуск lab4 и первую сборку ушло **2,56 с** против **2,35 с** у обычного ig++ и **3,36 с** у GCC. На шесть правок в этом же сеансе ушло **9,18 с** против **14,08 с** и **20,16 с** соответственно. Для разовой сборки этого файла быстрее обычный ig++.

![Сборка и правки без отладочной информации](lean-ru.svg)

Для `-O0 -g` выбран Debug. Для `-O0 -g0` тип сборки оставили пустым. От этого могут меняться определения Qt. Сравнивай компиляторы **внутри одной строки**.

**Условия.** Debian 13 amd64, Ryzen 5 3600, два логических процессора, Qt 6.8.2, Ninja `-j2` и mold. В начале каждого запуска нет объектов и сохранённого состояния компилятора. Отключены PCH, unity и кеш объектов. Файловый кеш системы мог быть прогрет. На машине параллельно могли работать другие программы.

В качестве [эталона](../tools/vanilla) использовали исходный C++ компилятор GNU 16.2 через `-B`. У всех вариантов одни и те же драйвер, стандартные заголовки, библиотеки и линковщик. Столбец ig++ показывает [exp2](../../README.md#install) без сессии. В lab3 использовали `edit`, в lab4 — `edit --overlap`. Время обычной сборки включает каждый вызов `cmake --build`. В сессии учтены запуск, чтение плана и ожидание очередного приглашения. Настройка CMake, запись правок, паузы и проверки готовых программ не входят в замер.

Там, где четыре варианта, каждый запускали четыре раза с переменой порядка. Для трёх вариантов сделали по три запуска. Всего **66 сессий и 704 успешные линковки**. Небольшие различия чувствительны к нагрузке на компьютер. [Полный Qt из 8 691 команды](../results/qt6/) собирали обычным ig++. Такого замера lab4 пока нет.

### Что дал ранний запуск ассемблера

Ещё 16 сессий провели на одном lab4 с теми же двенадцатью правками sdktool. Меняли только `--overlap` и порядок запусков в четырёх парах для каждого набора флагов. В таблице медианы в секундах за правки. Процент показывает медиану изменений внутри пар. Минус означает экономию времени. Последний столбец показывает, в скольких парах ранний запуск выиграл.

| Флаги | Последовательно | С перекрытием | Изменение | Победы |
|---|---:|---:|---:|---:|
| -O0 -g | 11,41 | 10,90 | -4,43% | 4/4 |
| -O0 -g0 | 8,43 | 8,17 | -3,06% | 4/4 |

[Ассемблер](runtime/pipeline.py) может читать результат по частям, пока компилятор ещё работает. При старте второе место должно быть свободно. Другая задача может появиться позднее, поэтому на загруженном компьютере лучше оставить обычный режим. Перед выдачей объекта сверяем весь поток с законченным файлом. На первую сборку, группы QML и `-j1` этот флаг не влияет.

### Что проверили

При одинаковой правке внутри каждого сравнения должны совпасть объекты, зависимости, библиотека при её наличии, программа и результаты её проверок. Между отдельными опытами временный путь может отличаться. В отдельных запусках с `--check` сверили 208 ускоренных объектов с независимыми вызовами ig++ вместе с файлами зависимостей, сообщениями и кодом завершения. При расхождении обычный компилятор собирает файл заново, а проверка всё равно сообщает об ошибке.

Проверили 28 вариантов записи стандарта от C++98 до C++26, семь сочетаний отладочных флагов, привязку к строкам, изменение макросов времени и ссылок на заголовки, ошибки и их исправление. При [искусственных сбоях](faults.py) подменяли объект и зависимости, моделировали зависание, обрыв передачи и изменение ассемблерного кода. [Переход на обычный компилятор](fallbacks.py) проверили в том числе с PCH, LTO, раздельной отладочной информацией, принудительным включением заголовков и повторяющимися исходниками. При `-g3` состояние остаётся за одним файлом.

Используй lab4 на доверенных проектах. Пока компилируется файл, его входные данные должны оставаться стабильными. Если Ninja пропустил нужную пересборку, компилятор не увидит эту команду.

**Сборка из исходников.** В новом каталоге [заново собрали пакет](rebuild) в два потока. Проверили все 116 записей в списке исходных файлов. Совпали семь изменённых файлов GCC, профили и двоичный файл программы запуска. Побайтно совпали 23 из 25 установленных файлов. Различаются только `cc1plus` и запись о его сборке. Различаются и секции .text в ELF. Хеши пакетов отличаются. Пересобранный пакет прошёл те же проверки заголовков, режимов языка, времени, обработки ошибок и перехода на обычный компилятор. На графиках везде пакет из релиза.
