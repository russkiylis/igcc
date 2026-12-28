# Reusing the C++ parser after a source edit

[По-русски](#по-русски) · [Raw results](results/) · [Offline verifier](verify.py) · [Reproduce](#reproduce)

**1.214 s → 0.390 s for a complete incremental build** of the small Qt 5 + Eigen example. The median of eight edits includes CMake, Ninja, compilation, assembly and linking. A different test with six Qt 6 sources reduced the median sum of object build times from 22.119 s to 13.818 s. These experiments used real source rewrites, no PCH files, no unity build and no object cache. The compiler keeps an in-memory snapshot after the headers.

**Research only.** This code is separate from the installed igcc packages. It assumes a controlled, immutable set of inputs apart from the part of the main source being edited. Do not point it at a live project. Arbitrary filesystem changes, macros and pragma state remain open problems.

![Initial, edited and header-change builds with the same compiler](cmake-en.svg)

[Clean builds with a shared header](../siblings/) extend this idea to different files. That experiment has its own compiler, safeguards and measurements.

### What changed

GCC 16.2 normally lexes the entire C++ translation unit before parsing it. Keeping only the parser alive would retain tokens from the old source. [The generator](generate.py) changes two translation units in a private copy of the reviewed compiler.

1. [libcpp](boundary.inc) pauses after returning from the last fixed include, before normalizing the next logical line. It keeps the actual main-file buffer and line maps on the stack.
2. The parser consumes the prefix, then pauses in its outer declaration loop. Positions point into the token array. We reserve space for the suffix before parsing and decline requests that would relocate live pointers.
3. [One parent](session.inc) waits on a pipe. A child rereads the file through libcpp, compares the fixed bytes, lexes and parses the new suffix, finishes the full translation unit and exits. Only one child runs at a time. The assembler runs on every successful request.
4. [The CMake test](build_test.py) uses a compiler launcher for exactly one command. It checks the whole small source directory before and after each request. Editing a private header creates a new session. The controller accepts a fixed command signature over a local Unix socket in a temporary directory. It never executes command text from that socket.

### What the numbers cover

Both timed paths use **the same experimental cc1plus** built with Clang 19, the 0.5 exp2 training profile and ThinLTO, before BOLT. Clang discarded counters for functions whose control flow changed. The published 0.5 exp2 compiler was also run separately to verify outputs. Its median sum for the six edited Qt objects was 20.727 s. That extra verification block ran later, outside the alternating pairs.

* **Small application.** Debian 13, Ryzen 5 3600, two available CPU threads, `-j2`, Qt 5, Eigen, templates, PImpl, AUTOMOC and a worker thread. Nine handwritten units plus generated moc code. C++20, `-O0 -g0`, mold. Each edit changes three constants in one file. Both sides ran the application after every build and matched an independent answer, object bytes and the 538 dependencies of the selected object. Checks ran outside the build clock. The first build and private-header change each have only one observation per side. Their observed costs increased. The entire 14-step sequence, including two idle checks and an undo, took 19.317 s vs 11.311 s.
* **Six real Qt 6.8.2 sources.** The [locked selection](../../../bench/github/quick.json) contains eight commands. The resource file has no leading includes and the moc unit consists only of includes. We changed one literal at a fixed location in each other file, using four distinct revisions and alternating the order of the two paths. These are serial object builds, not a full Qt build. Each file has its own parent. The total is the median of four sums, not the mean of the ratios. All 24 edited objects were faster and all 30 original and edited objects, dependency files and diagnostic streams matched the direct and released compilers byte for byte. The original objects also match the [earlier run](../../review/qt6-ryzen.json).
* **Startup matters.** The sum of the six initial compiles was 22.265 s vs 23.004 s including session preparation. Initial compile plus four changes per file took 110.568 s vs 78.268 s. Holding thousands of these parents is unrealistic. RSS includes shared pages. It is neither private memory nor a measurement of the peak of the whole build.

| Qt 6 source | Direct, ms | Resumed, ms | Speedup | Waiting parent, MiB RSS |
|---|---:|---:|---:|---:|
| qcbordiagnostic.cpp | 1,386 | 350 | 3.96× | 340 |
| qmetatype.cpp | 3,004 | 2,203 | 1.36× | 241 |
| qv4sequenceobject.cpp | 2,761 | 1,090 | 2.53× | 480 |
| qquickrhiitem.cpp | 3,373 | 980 | 3.44× | 627 |
| tst_qjsengine.cpp | 10,728 | 9,019 | 1.19× | 556 |
| gridview_qml.cpp | 922 | 184 | 5.00× | 224 |

### When a checkpoint is unsafe

In an earlier version, an active `#pragma GCC optimize` across the split changed an object at `-O0`. A header parse warning and a suffix preprocessor warning appeared in the opposite order at both optimization levels. [The counterexamples](probe.py) now trigger a refusal. Out of 50 boundary probes, 20 matched and 30 explicitly refused. A refusal is **not** a successful compile. A general integration must fall back to the ordinary driver. This lab fixture only handles the tested subset.

[The matrix](matrix.py) covers 28 ISO/GNU spellings plus four driver configurations, including edits, template errors, recovery and running a linked program. Another 124 requests cover diagnostics, dependencies, macros, line endings, variable-size edits and refusals across four flag sets. Matching these cases cannot establish general compatibility. The direct protocol checks the main file prefix only. It does not track arbitrary include search changes, external generated inputs or plugins. The experiment has no support for modules, PCH, arbitrary compiler invocations or simultaneous editing during compilation.

## По-русски

**Пересборка небольшого проекта Qt 5 и Eigen после правки одного `.cpp` сократилась с 1,214 до 0,390 с.** Это медиана восьми запусков `cmake --build` с линковкой. Сохранённое в памяти состояние ускоряет следующие изменения того же файла. Готовые объекты между правками не используются. Файлов PCH и unity-сборки нет.

**Пока это отдельный опыт.** В установочных пакетах такого режима нет. Проверки опираются на заранее известный набор файлов и неизменяемую системную часть. Использовать протокол на произвольном рабочем проекте пока нельзя.

![Сборка с нуля, правка одного исходника и изменение заголовка](cmake-ru.svg)

### Что делает компилятор

GCC сначала читает токены всего `.cpp`, поэтому при сохранении только парсера у него осталось бы старое тело файла. [Изменение в libcpp](boundary.inc) приостанавливает чтение после последнего выбранного заголовка. [Парсер](session.inc) доходит до границы между объявлениями и ждёт. Для каждой новой версии запускается дочерний процесс. Он читает файл заново, сверяет начало, разбирает изменившуюся часть и завершает обычную генерацию кода. Место под новые токены зарезервировано заранее. Перенос массива сломал бы сохранённые в парсере указатели.

В опыте с CMake такой сеанс получает ровно одна команда компиляции. Перед каждой правкой и после неё проверяется весь каталог исходников маленького проекта. Если изменился заголовок, сеанс создаётся заново. На это уходит время. Первая сборка заняла 5,890 против 6,030 с, правка приватного заголовка 1,255 против 1,355 с. Обе пары измерены по одному разу. Вся последовательность из 14 шагов с созданием сеанса, восемью правками, сменой заголовка, ещё одной правкой, отменой и двумя пустыми сборками заняла 19,317 против 11,311 с.

Стенд работал под Debian 13 на Ryzen 5 3600 с двумя доступными потоками. В приложении девять исходников и код AUTOMOC, C++20, шаблоны, PImpl и рабочий поток Qt. Сборка с `-O0 -g0`, Ninja и mold. Каждая правка меняет три константы. После каждой сборки отдельно проверены байты выбранного объекта, 538 зависимостей и фактический ответ программы.

### Как читать таблицу Qt 6 выше

Первый числовой столбец показывает обычный запуск, второй — запуск с сохранённым состоянием в миллисекундах. Справа указаны ускорение и память ожидающего процесса. Взяли шесть настоящих исходников Qt 6.8.2 и изменили по одному литералу четырьмя разными способами. У двух других файлов [исходной восьмёрки](../../../bench/github/quick.json) нет подходящей границы. Одна единица состоит из включений, в другой нет начальной группы заголовков.

Каждую пару запускали в переменном порядке. Во всех 24 правках опыт оказался быстрее. Медиана сумм времени для шести файлов снизилась с 22,119 до 13,818 с. С учётом первой компиляции и четырёх правок для каждого файла вышло 110,568 против 78,268 с. В этом опыте измеряется создание объектов, без сборки и линковки всего Qt. Хранить по процессу на каждый файл огромного проекта слишком дорого. RSS включает в том числе общие страницы памяти.

Для обеих сторон использовали один опытный бинарник GCC 16.2 до BOLT с профилем exp2 и ThinLTO. При изменении кода Clang исключил часть счётчиков старого профиля. Отдельно компилировали опубликованным exp2. Его медиана составила 20,727 с, этот блок запускался после парных измерений. Все 30 объектов Qt, файлы зависимостей и диагностические сообщения совпали побайтно внутри каждой тройки. Контроль исходных объектов также совпал с [предыдущим замером](../../review/qt6-ryzen.json).

### На чём сломалась первая реализация

Активная `#pragma GCC optimize` на границе меняла объект при `-O0`. Предупреждения разбора заголовка и препроцессора в теле могли поменяться местами. [В проверке границ](probe.py) теперь 20 точных совпадений и 30 отказов от продолжения. Отказ требует обычной компиляции. Выдавать его за успешно собранный объект нельзя.

Проверили 28 вариантов написания стандартов ISO и GNU, ещё четыре конфигурации запуска и 124 запроса на пограничных примерах, включая ошибки и восстановление после них. Для произвольных проектов остаются открыты вопросы зависимостей, новых файлов в путях поиска, модулей, плагинов, состояния прагм и редактирования во время сборки. Сам протокол сверяет только начальные байты основного файла. Проверка каталога в опыте с CMake имеет смысл только для данного закрытого набора.

## Reproduce

Verify the stored measurements with Python 3.11+ in the repository root. Для проверки сохранённых данных не нужен собранный GCC.

~~~sh
dir=next/experiments/resume
python3 -B "$dir/test_harness.py"
python3 -B "$dir/verify.py"
python3 -B "$dir/chart.py"
~~~

For new measurements use a disposable Linux environment, an installed amd64 exp2 package and its [matching GCC build tree](../../BUILD.md). Keep the native Clang/ThinLTO outputs, `compiler.profdata` and the patched `src-igcc` under `$work`. Use the same CMake, Ninja, Qt 5, Eigen and mold requirements as the [edit fixture](../../../bench/edit/). The small Qt 6 replay also requires the [pinned archive](../../../bench/github/quick.py) from a matching Qt build. It is not included here. Commands create new files and refuse to replace results.

~~~sh
set -eu
dir=$PWD/next/experiments/resume
ref=/usr/lib/igcc/toolchains/16/bin/g++
tool=$work/resume/cxx
out=$work/measured
mkdir "$out"
bash "$dir/build" "$work" "$work/resume"
python3 -B "$dir/screen.py" "$tool" "$out/edits.json" --archive "$archive" --rounds 4 --reference "$ref"
python3 -B "$dir/probe.py" "$tool" "$ref" "$out/probes.json"
python3 -B "$dir/matrix.py" "$tool" "$ref" "$work/src-igcc" "$out/matrix.json.gz"
python3 -B "$dir/build_test.py" "$tool" "$out/cmake.json" --rounds 8
gzip -n "$out/edits.json" "$out/probes.json" "$out/cmake.json"
python3 -B "$dir/verify.py" --root "$out" --archive "$archive"
~~~

The offline verifier checks the recorded source identities and measurements. With the original material present, `verify.py --source "$work/src-igcc" --archive "$archive"` also regenerates both modified compiler units and all Qt edits for comparison to the published hashes.
