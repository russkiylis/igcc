# Reproduce the Qt 6.8.2 comparison

Use an isolated Debian 13 amd64 build account, Python 3.13, CMake 3.31, Ninja, GNU time, pkg-config, binutils, Perl and the [Qt build dependencies](../../../bench/github/README.md#как-воспроизвести). Install [the igcc 0.5.0 preview](../../BUILD.md#try-the-package) first. Use a fresh working directory with no spaces. The commands start from this repository. The extracted compiler packages stay in the working directory. They do not change the system compiler.

## Prepare one source tree

~~~sh
set -eu
repo="$PWD"
lab="$repo/build/qt16-01"
mkdir -p "$lab"
python3 -B next/tools/extract.py --arch amd64 --with-mold --into "$lab/tools"
python3 -B bench/github/sources.py fetch "$lab/downloads" --only real
python3 -B bench/github/sources.py extract "$lab/downloads" --only real --root "$lab/qt"
cd "$lab/qt"
q="$repo/next/tools/qt_build.py"
python3 -B "$q" prepare
~~~

The [archive manifest](../../../bench/github/sources.json) pins the top-level Qt checkout and seven modules. The `prepare` command adds a missing `#include <cstdint>` to the copy of glslang in qtshadertools. Both GNU builds failed in that header on the original input. The script checks the source digest before and after the single edit. All compilers use the same copy. For a QtCore-only run skip this step.

## Run and compare

~~~sh
qt_run() {
    python3 -B "$q" "$1" --driver "$2" --tools "$lab/tools" --target all --jobs 10
}
qt_run configure gcc
qt_run configure igcc
python3 -B "$q" verify results/real-gcc-plan.json results/real-igcc-plan.json
qt_run build gcc
qt_run build igcc
python3 -B "$q" verify results/real-gcc-summary.json results/real-igcc-summary.json
python3 -B "$repo/next/tests/qt_tree.py" results/audit.json --build . --jobs 4
qt_run tests gcc
qt_run tests igcc
python3 -B "$repo/next/tests/qt_ctest.py" results/ctest.json --results results
qt_run edits gcc
python3 -B "$repo/next/tools/qt_costs.py" results --logs results
python3 -B "$repo/next/tests/qt_svg.py" results/svg.json --build . --tools "$lab/tools"
python3 -B "$repo/next/tests/qt_svg.py" results/svg.json
~~~

- The timer covers the Ninja build including code generators and linking. Configuration, testing, object inspection and source extraction are separate. A clean build starts without objects. Filesystem caches can still be warm. Use a new directory for every repetition and reverse the compiler order.
- The GNU plans must match after normalizing the compiler executable and paths to the source and build directories. Check the number of commands before starting. Installed dependencies can change the list of Qt targets. `collect` can parse the original build logs again without timing an incremental run.
- Qt tests whether the compiler can produce a precompiled header during configuration. The plan checker rejects its use in the build and checks the timed Ninja log. The only permitted PCH artifact belongs to that configuration probe.
- `edits gcc` runs **both** GNU builds. It alternates their order across four rounds. The [three edits](../../../bench/github/edits.py) affect the Gallery example's application name, a QML width and metadata in Contact List's model header. The runner checks rebuilt objects, links, an idle run before and after, and restores the sources. Results go to `results/edits/edits.json`. Use this only on the disposable Qt tree.
- For a separate Clang run use `qt_run configure clang`, `qt_run build clang` and `qt_run tests clang`. Pass all three summaries to `verify` and use a fresh CTest summary with `--clang`. Qt can choose different flags for Clang. GNU and Clang plans are checked separately.
- The optional SVG replay uses the compilation database without invoking Ninja or linking. It runs each group of 41 objects four times per compiler and verifies each new object against the same compiler’s original object after stopping the timer.
- For the laptop replace `--target all --jobs 10` with `--target Core --jobs 4`. Omit `tests`, `edits` and the two `qt_svg.py` commands, which require the full targets. A configured project with over 8,000 commands does not mean all those objects were built.

## Repeat edits for all targets and two applications

Once all three clean builds have finished, keep the same `lab` and `repo` variables. Run this only in the disposable source tree. The script temporarily edits three pinned Qt example files and restores them after each block.

~~~sh
python3 -B "$repo/next/tools/qt_scope.py" results/scope.json --tools "$lab/tools" --clang
python3 -B "$repo/next/tools/qt_scope.py" results/scope.json --clang
~~~

The four columns give median seconds without edits, after a C++ edit, after a QML edit and after a header edit. The two goals are Gallery and Contact List. The checker rejects a different set of compiled objects or linked applications for any edit. Leave out `--clang` on both lines for a GNU-only experiment.

## Compare code on identical inputs

The distribution compiler has different headers, paths and configuration. For a second control use the original GNU front ends from [the same compiler build](../../BUILD.md). This uses the measured igcc tree and the same driver, headers, generated files and output flags, changing only the front ends. Run before the edit replay, or after confirming the restored objects still have their original digests.

~~~sh
base="$repo/build/gcc16/vanilla-stage/usr/lib/igcc/toolchains/16"
python3 -B "$repo/next/tests/qt_reference.py" results/reference.json \
    results/real-igcc-summary.json --build . --tools "$lab/tools" \
    --original "$base/libexec/gcc/$(gcc -dumpmachine)/16" --jobs 4
~~~

The default is a full replay. To restrict it to **every** object with a different disassembly in a schema 2 audit, add `--differences results/audit.json`. The report records the two SHA-256 hashes per object and ties the selection to the audit. This check covers precisely the files listed. It cannot establish compatibility for other projects, or replace an ABI or behavior test.

## По-русски

Собирай в отдельном каталоге Debian 13. Первый блок загружает зафиксированные версии инструментов и исходников. Перед полной сборкой `prepare` добавляет один заголовок в общую тестовую копию Qt. Исходный архив остаётся прежним. Для одной QtCore этот шаг пропусти.

Во втором блоке сначала проверь планы. Должны совпасть команды GNU после замены путей, число объектов и флаги. Время считаем от запуска Ninja до завершения, вместе с генерацией кода и линковкой. Настройка CMake и тесты в него не входят. Для повторения бери свежий каталог и меняй порядок компиляторов. Если доступен только ноутбук, замени цель на `Core` и число задач на 4. Полные тесты, правки примеров и оба вызова `qt_svg.py` тогда пропусти.

Дополнительный запуск `qt_svg.py` повторяет каждую из 41 компиляции Qt SVG четыре раза на каждом компиляторе без линковки. После каждого замера он проверяет байты объектов по исходной сборке тем же компилятором.

Команда `edits gcc` меняет три файла примеров и запускает обе сборки после каждой правки. Сценарий проверяет список затронутых объектов и линковок, затем возвращает исходники на место. Встроенные тесты отдельно проверяют поведение Qt. Третий блок нужен, чтобы разобраться с отличиями объектных файлов. Он подставляет исходные программы GNU GCC 16.2.0 при тех же заголовках, что у igcc. Параметр `--differences` ограничивает выборку объектами с отличающимся дизассемблированным кодом.

Для проверки выбора целей после трёх полных сборок выполни обе команды с `qt_scope.py` выше. Первая меняет три зафиксированных файла в тестовой копии Qt и возвращает их содержимое после каждого блока. Вторая проверяет сохранённые результаты. Столбцы показывают медианы в секундах без изменений, после правки C++, QML и заголовка. Сборка двух примеров подходит для локальной проверки. Перед поставкой проекта проверь все цели.
