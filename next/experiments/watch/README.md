# Rebuilding after editing a C++ source

**The test changes actual Qt Creator code and relinks the program after each edit.** The compiler keeps the common Qt declarations and then parses a selected file’s private includes once. A change to its body can start there. Changing the file or a header can invalidate that state. [По-русски ↓](#по-русски)

![Clean builds and edits](edits-en.svg)

## What was timed

- [Qt Creator 16.0.1, sdktool](https://github.com/qt-creator/qt-creator/tree/v16.0.1/src/tools/sdktool), 25 objects including two MOC units, one static library and an executable. The original CMake project runs under Ninja with two jobs and mold. Ryzen 5 3600, Debian 13 amd64, Qt 6.8.2, C++20, `-O0 -g0`. The machine can have other work. The filesystem can be warm.
- Four balanced rounds with the original GCC 16.2 C++ engine, [released igcc](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2), and the exact same experimental compiler running with sharing off and on. All use the same installed igcc driver, headers and link setup. The unmodified engine is built separately. No PCH, unity build, cached objects or previous compiler process at the start of a round.
- Each variant starts with an empty build directory. The clock starts after configuration. Setup of both parser processes is charged to the clean build. 17 source files share parsed declarations across these two slots. Edits then keep the processes alive. The 16 rebuilds include compiler transitions, CMake launches, assembly, archiving and linking. Shutdown is in the session total. Writing the edit, hashing outputs and running the checks are outside the timers.
- [Four changes each](source_edits.py) in `findkeyoperation.cpp`, `getoperation.cpp`, `rmdeviceoperation.cpp` and `addkitoperation.cpp`. Help text, log severity, return code, then a second text edit. Each source version is new. No replay of a cached object.
- Each edit must change exactly the requested object, the library and the executable. For the same input across builds the test compares all 25 object hashes, Ninja dependencies, archive, binary and `--help` output. The separate [serial test](timing.py) also compares raw depfiles and diagnostic streams.
- The serial test used 19.689 s from separate compilations and 7.447 s with the common parse and all four transitions. This excludes linking. The chart above uses the [application test](app.py).

## What is left to improve

The median of 16 edits was **29.838 s for GCC, 20.385 s for released igcc, 21.826 s for the separate trial and 10.559 s with sharing**. Against released igcc, sharing plus the new engine gave 1.93× for edits. The experimental engine by itself was slower. Across the complete session including the first build and closing the parsers, medians were 51.518, 34.522, 37.028 and 20.918 seconds in the same order.

Of the 10.559 seconds, 5.626 went to the compiler child and its request, 0.368 to the driver and assembler, and 0.161 to switching files. The residual 4.403 seconds includes the build system, launcher, archiver, linker and other overhead. These are rounded component medians. For a 5× gain against GCC, the entire sequence must take at most 5.968 seconds. Holding all other components fixed would leave only 1.035 seconds for the compiler child. Measuring those other components separately is important.

## Where the checks happen

[The preprocessor](inputs.inc) records files opened by libcpp, missed paths, possible precompiled headers and search directories, including missing directories that GCC discards early. Before reusing a state, the child checks identities, permissions, sizes, modification and change times at nanosecond resolution. A new higher-priority header can matter even if every file in the old depfile is untouched. Saving a source beside a header must not invalidate it solely due to a directory timestamp.

[The second stop](deeper.inc) lives in one child of the shared parser. The explicit main source is reread, with a byte comparison before the boundary. A child compiles each body. Closing that short session returns control to the pristine shared parser. A refusal produces no object. A real launcher must retry the current invocation from scratch.

[36 tests](invalidate.py) cover 18 cases at both `-O0` and `-O2`. Ten requests matched a direct compile, including an intentional error and a warning. Two main prefix edits and 24 changes to the header search were refused. The latter include a newly present optional header, earlier search directory, replaced symlink, removed file and in-place change with restored file size and mtime.

This experiment assumes an unchanged toolchain, local Linux filesystem with reliable metadata and no simultaneous writes within one compiler invocation. Metadata is not a content proof. The workload is a specific edit sequence in a small utility. It cannot predict the speed of a whole Qt build. This code was developed after the lab1 package.

## Verify

```sh
python3 -B next/experiments/watch/test_branch.py
python3 -B next/experiments/watch/audit.py
python3 -B next/experiments/watch/chart.py
```

To regenerate compiler sources and edit hashes, add `--source "$WORK/src-igcc" --archive "$QT_CREATOR_TAR_GZ"` to the audit. The [build](build) uses the native tree described in the [lab recipe](../../lab/rebuild). Repeat the experiment only inside a disposable non-root build environment.

```sh
e=next/experiments
bash "$e/watch/build" "$WORK" "$OUT"
bash "$e/siblings/tune" "$OUT" "$WORK/bundle/distfiles" "$OUT/bolt" prior
install -m700 next/lab/nested "$OUT/bolt/nested"
python3 -B "$e/watch/timing.py" "$OUT/bolt/nested" "$QT_CREATOR_TAR_GZ" timing.json
python3 -B "$e/watch/invalidate.py" "$OUT/bolt/nested" invalidate.json
python3 -B "$e/watch/app.py" "$OUT/bolt/nested" "$QT_CREATOR_TAR_GZ" app.json.gz --plain "$PLAIN_GCC_DIR"
```

## По-русски

![Сравнение сборок и правок](edits-ru.svg)

**Что изменили в GCC.** Сначала сохраняем результат разбора общих заголовков. При переходе к конкретному файлу продолжаем разбор до конца его собственных включений. Теперь можно менять тело функций. Для каждой правки запускается дочерний процесс с уже разобранными объявлениями, который заново компилирует изменённый текст. При переходе к другому файлу возвращаемся к общему состоянию.

В `sdktool` изменяли четыре настоящих исходника, по четыре версии каждого. Каждый раз пересобирались один объект, библиотека и исполняемый файл. Время включает запуск CMake, сборку и линковку. Начальный разбор оплачен в колонке «С нуля». После каждой сборки сравнивали все 25 объектов, зависимости Ninja, архив, программу и вывод `--help`. Отдельная серия без линковки сравнивает также файлы зависимостей и сообщения компилятора.

Относительно выпущенного igcc выигрыш на пересборках составил **1,93 раза**. Без общего разбора опытная сборка компилятора даже медленнее выпущенной. Из 10,559 с на компилятор с обработкой запросов ушло 5,626 с, на ассемблер с драйвером — 0,368 с, на переходы между файлами — 0,161 с. В остатке 4,403 с, куда входят CMake, Ninja, запуск команд, архиватор и линковщик. Если остальное останется как есть, для ускорения в пять раз к GCC компилятору придётся уместиться примерно в одну секунду на все 16 правок.

**Почему важны отсутствующие файлы.** Если вчера `config.h` был только во втором каталоге, а сегодня он появился в первом, ни один файл из прежнего списка зависимостей не изменится, хотя программа может измениться. Поэтому компилятор проверяет и неудачные попытки открыть файл. В 36 проверках он 26 раз отказался от устаревшего состояния. Остальные десять запросов совпали с обычным запуском, включая ошибку и предупреждение.

Это опыт на небольшой утилите Qt Creator с двумя потоками, `-O0 -g0`, без PCH, unity и кеша объектов. Между правками процессы компилятора оставались запущенными. Проверка опирается на метаданные локальной файловой системы Linux. Во время одного вызова компилятора исходники должны оставаться неизменными. Код эксперимента появился после выпуска lab1.
