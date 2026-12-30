# What changed in GNU GCC 16.2?

**On a Qt Quick Debug target, an unmodified GCC C++ compiler took 52.52 s, ordinary ig++ took 36.61 s and an igcc-lab lab4 session took 17.51 s.** All three built the same 70 objects and linked the same program. Two things contribute. First we build a faster compiler executable. Then, if you choose a session, we avoid repeating part of its work.

[Lab6 on Qt Creator](../next/angles/RESULTS.md) · [Lab4 charts](../next/debug/RESULTS.md) · [Lab5 and per-edit speedups](../next/headers/RESULTS.md) · [Try it with CMake](QUICKSTART.md#faster-rebuilds-with-igcc-lab) · [По-русски](#по-русски)

[Rebuild lab4 byte for byte](../next/experiments/reproduce/) · [Compare the three compiler builds](../next/experiments/reproduce/results/comparison.json)

## What runs when you type ig++

[Read the full modified C++ files, see the individual diffs and build them directly](../compiler/).

GCC's driver selects a compiler, assembler and linker. The C++ compiler is called `cc1plus`. The amd64 package ships a modified build of GCC's C++ compiler alongside the GNU driver, standard library, runtime and tools. CMake sees GNU 16.2.0. You can inspect the choice locally.

```sh
ig++ -dumpfullversion
ig++ -print-prog-name=cc1plus
ig++ -### -c example.cpp
```

The last command prints the planned invocations for an existing source file. It does not compile it. The lab session uses a separate executable at `/usr/lib/igcc-lab/cc1plus` for eligible tasks.

* **Building the compiler.** We used Clang 19 to build GCC itself. The [build](../next/BUILD.md) uses execution counts recorded during training (PGO), cross-file optimization (ThinLTO) and rearrangement of the linked compiler's machine code (BOLT). Your program still goes through GCC. It does not inherit those build options.
* **Scanning text.** [libcpp/lex.cc](../next/patches/amd64-scan.patch) looks for line breaks, carriage returns, backslashes and question marks in groups of bytes. It selects SSE2 or AVX2 for the host and handles the short tail separately. An older x86 CPU can run the same compiler. This choice sets no instruction requirements on your program.
* **C++ types and x86 attributes.** [gcc/cp/decl2.cc](../next/patches/visibility.patch) answers some simple symbol visibility questions without walking a type graph. [gcc/config/i386/i386-options.cc](../next/patches/amd64-options.patch) can recognize repeated checks of the same target attributes under matching options.
* **Memory and errors.** [GCC's garbage collector](../next/patches/memory.patch) takes memory limits into account. A [diagnostic input fix](../next/patches/refill.patch) avoids rescanning the start of very long lines. A [file ownership fix](../next/patches/pch-close.patch) removes a duplicate close on a PCH path. PCH was off in these tests.

The [complete patch list](../next/PORTING.md) includes the limits of each change. The difference between 52.52 s and 36.61 s measures the whole executable. These times cannot tell you how much any single patch contributed.

## What a session adds

Suppose Ninja asks for two different C++ files. Both start with the same large generated include sequence and use identical compiler options in the same directory.

1. The [launcher and planner](../next/debug/runtime/planner.py) identify a supported pair of commands within a group. The edited [lexer](../next/experiments/resume/boundary.inc) and [C++ parser](../next/experiments/resume/session.inc) stop after the common part and keep that process alive.
2. A child process continues each compilation. Linux `fork()` lets the children share unchanged memory pages. Each child builds its own definitions and object. The [file switch](../next/experiments/siblings/files.inc) and [dependency update](../next/experiments/siblings/mkdeps.inc) keep the source name and target specific to that command.
3. For the [tested QML output](../next/experiments/qml/header.inc), 64 generated files could share the same initial work. With two compiler slots the recorded run needed two initial parses and reused that state for 62 more files. Qt still generated the C++ and GCC still produced every object.
4. Lab4 [extends sharing to ordinary Debug builds](../next/experiments/dwarf/inject.py). The compiler checks the DWARF format and level. A `-g3` task keeps its own parser. Some files with unique includes can use an individual parser again when you edit them.
5. On later edits, [`--overlap`](../next/debug/runtime/pipeline.py) can feed early assembly to another process when a slot is free. It checks the streamed bytes against the finished file. This switch had no role in the clean build above.
6. [Lab5](../next/headers/) recognizes generated QML sources in subdirectories. With `--guards`, it can also resume inside headers where different names protect the same first include. The [planner](../next/experiments/qtguards/route.py) only proposes groups. The [modified preprocessor](../next/headers/merge.py) checks that the guard can change safely, including whether it has already been observed. When a function immediately follows the first include, the compiler can resume from the original point without trying to find a second one.
7. `--keep src/main.cpp` requests a separate parser for one eligible individual file from its first compilation. It can make the first edit faster. The [sdktool experiment](../next/experiments/keep/) used about 311 MiB of additional resident memory. Use [`igcc-lab-plan`](../next/headers/COVERAGE.md) before a long build to see whether that file is already in a group.
8. [Lab6](../next/angles/RESULTS.md) with `--angles` accepts literal angle-bracket includes. Suppose `a.cpp` includes `a.h` and `b.cpp` includes `b.h`. Both headers start with `#pragma once` and `#include <QMetaType>`. If the other checks pass, the compiler can parse `QMetaType` once and continue with each input. The [lexer](../compiler/lab6/libcpp/lex.cc#L4099) compares the consumed bytes. In a 48-file Qt Creator target, 29 files used this path. Eleven started a parser and eighteen reused an existing one.

An active parser costs memory. The session tracks [inputs and include searches](../next/experiments/watch/inputs.inc), discards stale state and sends unsupported requests to the normal compiler. Use a trusted project and avoid modifying inputs during a build. The first run with [`--check`](../next/angles/README.md) also compiles accepted objects independently with ig++ and compares their contents, dependencies, diagnostics and exit codes. Time subsequent sessions separately without that extra work.

## How far do the numbers travel?

The small comparison used the same driver, standard headers, libraries, mold, Ninja and two CPU threads. The [16.2 control](../next/tools/vanilla) used an unmodified GNU frontend selected via `-B`. Each column is a median of four sessions, starting without existing objects, PCH, unity builds or object caching. The filesystem could still cache source files.

The [8,691-compilation Qt build](../next/results/qt6/) compared ordinary ig++ with Debian GCC 16.2. It saved 12.0% on the Ryzen system. This run used the ordinary compiler. On the same database [igcc-lab-plan with lab5](../next/headers/COVERAGE.md) found 1,716 potential group members with `--guards`. Measuring the actual time requires a separate build.

## По-русски

**На небольшой цели Qt Quick в Debug исходный компилятор C++ из GCC 16.2 потратил 52,52 с, обычный ig++ — 36,61 с, а сеанс igcc-lab lab4 — 17,51 с.** Каждый собрал те же 70 объектных файлов и слинковал ту же программу. Выигрыш складывается из двух частей. Сам исполняемый файл компилятора работает быстрее. В сеансе можно дополнительно пропускать повторную работу.

[Lab6 на Qt Creator](../next/angles/RESULTS.md#по-русски) · [Графики lab4](../next/debug/RESULTS.md#по-русски) · [Lab5 и ускорение отдельных правок](../next/headers/RESULTS.md#по-русски) · [Как попробовать с CMake](QUICKSTART.md#быстрая-пересборка-с-igcc-lab)

[Как повторить сборку lab4 байт в байт](../next/experiments/reproduce/#по-русски) · [Сравнение трёх сборок](../next/experiments/reproduce/results/comparison.json)

### Что запускается по команде ig++

[Открой целые изменённые файлы C++, посмотри наши правки отдельно и собери компилятор прямо из них](../compiler/#по-русски).

Драйвер GCC выбирает компилятор, ассемблер и линковщик. Исполняемый файл компилятора C++ называется `cc1plus`. В пакет для amd64 входят изменённый компилятор, драйвер GNU, стандартная библиотека, библиотеки времени выполнения и вспомогательные программы. CMake определяет его как GNU 16.2.0.

```sh
ig++ -dumpfullversion
ig++ -print-prog-name=cc1plus
ig++ -### -c example.cpp
```

Первая команда покажет версию, вторая — путь к компилятору. Последняя напечатает команды для существующего исходника без компиляции. Для подходящих задач в сеансе используется отдельный `/usr/lib/igcc-lab/cc1plus`.

* **Сборка самого GCC.** Для [сборки компилятора](../next/BUILD.md) использовали Clang 19. PGO учитывает, какие участки кода чаще выполнялись при обучении. ThinLTO позволяет оптимизировать вызовы между файлами. BOLT меняет расположение машинного кода в готовом компиляторе. Твой проект по-прежнему собирает GCC со своими флагами.
* **Чтение текста.** В [libcpp/lex.cc](../next/patches/amd64-scan.patch) компилятор ищет переводы строк, возвраты каретки, обратные косые черты и вопросительные знаки сразу в группе байтов. Он выбирает SSE2 или AVX2 по процессору машины сборки. Оставшиеся байты обрабатывает отдельно. На старом x86 можно запускать тот же пакет. Инструкции, которые разрешены в твоей программе, выбираются независимо.
* **Типы C++ и атрибуты x86.** В [gcc/cp/decl2.cc](../next/patches/visibility.patch) для простых случаев можно определить видимость символа без обхода графа типов. В [gcc/config/i386/i386-options.cc](../next/patches/amd64-options.patch) при совпадении настроек можно использовать результат предыдущей проверки тех же атрибутов процессора.
* **Память и ошибки.** [Сборщик мусора GCC](../next/patches/memory.patch) учитывает ограничения памяти. [При чтении строк для диагностики](../next/patches/refill.patch) убрали повторный просмотр начала длинной строки. Ещё [исправили двойное закрытие файла](../next/patches/pch-close.patch) в коде PCH. В замерах PCH отключали.

[Список патчей](../next/PORTING.md) описывает границы каждого изменения. Разница между 52,52 и 36,61 с показывает общий эффект замены компилятора. Вклад отдельной правки по этим цифрам определить нельзя.

### Что добавляет сеанс

Представь, что Ninja запрашивает два разных файла C++. Оба лежат в одной папке, используют одинаковые параметры и начинаются с одной и той же тяжёлой последовательности подключений.

1. [Планировщик](../next/debug/runtime/planner.py) находит такие команды в подходящей группе. Изменённые [лексер](../next/experiments/resume/boundary.inc) и [парсер C++](../next/experiments/resume/session.inc) останавливаются после общей части. Процесс с готовым результатом разбора остаётся в памяти.
2. Для каждого исходника работу продолжает свой дочерний процесс. Благодаря `fork()` в Linux неизменённые страницы памяти остаются общими. Каждый процесс разбирает свои определения и выпускает свой объектный файл. [Переключение исходника](../next/experiments/siblings/files.inc) и [обновление зависимостей](../next/experiments/siblings/mkdeps.inc) сохраняют правильные имена файлов и целей сборки.
3. В [проверенном примере с QML](../next/experiments/qml/header.inc) общую часть удалось выделить у 64 сгенерированных файлов. На двух потоках её разобрали дважды. Остальные 62 файла воспользовались этой работой. Qt сгенерировал код, а GCC собрал все объекты.
4. В lab4 [расширили этот механизм на обычный Debug](../next/experiments/dwarf/inject.py). Проверяем формат и уровень отладочной информации DWARF. При `-g3` парсер остаётся отдельным для каждого файла. Часть исходников с уникальными заголовками тоже удаётся ускорять при повторной правке того же файла.
5. При последующих правках [`--overlap`](../next/debug/runtime/pipeline.py) позволяет передать начало ассемблерного кода на свободный поток, пока компилятор дописывает конец. Затем сеанс сверяет переданные байты с готовым файлом. На показанную выше сборку с нуля этот флаг не влияет.
6. [Lab5](../next/headers/#по-русски) узнаёт сгенерированные файлы QML во вложенных папках. Флаг `--guards` разрешает искать общий участок в заголовках с разными защитными макросами. [Планировщик](../next/experiments/qtguards/route.py) находит кандидатов. [Изменённый препроцессор](../next/headers/merge.py) проверяет, можно ли сменить макрос и обращался ли код к его прежнему значению. Когда сразу за первым включением идёт функция, можно продолжить с первой сохранённой позиции.
7. С `--keep src/main.cpp` один подходящий файл получает свой процесс разбора с первой компиляции. Это может ускорить первую правку. В [опыте с sdktool](../next/experiments/keep/#по-русски) процесс занимал дополнительно около 311 МиБ оперативной памяти. Перед долгой сборкой [`igcc-lab-plan`](../next/headers/COVERAGE.md#по-русски) покажет, попал ли нужный файл в общую группу.
8. [Lab6](../next/angles/RESULTS.md#по-русски) с `--angles` распознаёт общий заголовок и в записи со скобками `<…>`. Например, `a.cpp` включает `a.h`, а `b.cpp` включает `b.h`. В обоих заголовках после `#pragma once` идёт `#include <QMetaType>`. Если остальные проверки пройдены, компилятор может один раз разобрать `QMetaType` и продолжить с разными исходниками. [Лексер](../compiler/lab6/libcpp/lex.cc#L4099) сверяет прочитанные байты. У 29 из 48 файлов в одном компоненте Qt Creator нашлась подходящая группа. Из них для 11 пришлось запустить парсер, а 18 использовали готовое состояние.

Открытый парсер занимает память. Сеанс учитывает [заголовки и пути их поиска](../next/experiments/watch/inputs.inc), сбрасывает устаревшее состояние и передаёт неподдерживаемые команды обычному компилятору. Используй проект, которому доверяешь. Дождись завершения сборки перед следующей правкой. При первом запуске включи [`--check`](../next/angles/README.md#по-русски). Он дополнительно компилирует принятые объекты через ig++ и сверяет содержимое, зависимости, сообщения и коды возврата. Время замеряй отдельно без этой дополнительной работы.

### Чего ожидать на большом проекте

В маленьком сравнении использовали один драйвер, одинаковые заголовки, библиотеки, mold, Ninja и два потока процессора. Для [контрольного GCC 16.2](../next/tools/vanilla) через `-B` выбирали исходный компилятор GNU. Взяли медианы четырёх сеансов, каждый начинался без готовых объектов, PCH, unity и кеша объектов. Часть исходников могла оставаться в файловом кеше системы.

В [большой сборке Qt на 8 691 компиляцию](../next/results/qt6/) обычный ig++ сэкономил 12,0% времени относительно Debian GCC 16.2 на Ryzen. В этом замере сеанс igcc-lab не использовали. В той же базе команд [igcc-lab-plan из lab5](../next/headers/COVERAGE.md#по-русски) нашёл 1 716 потенциальных участников групп с `--guards`. Реальное время покажет отдельная сборка.
