# Compiling a real Qt Quick Controls module

**47.075 s with GCC 16.2, 31.801 s with released igcc and 15.884 s with the sharing experiment.** We measured a fresh 70-object application that uses all 64 QML controls from one Basic style group. The clock includes QML code generation, the compiler processes, assembly and linking. [По-русски ↓](#по-русски)

![Clean Qt Quick module builds](controls-en.svg)

## What the compiler changes

The [full Qt plan](../../review/QT-GROUPS.md) indicated that many generated files have identical options. In this group, Qt's own `qmlcachegen` emits a resource name in an initial comment. The second line is always `#include <QtQml/qqmlprivate.h>`. Subsequent includes and code vary.

[One change in libcpp](header.inc) recognizes that exact two-line shape, permits a different length of the restricted resource name and resumes at the correct offset. It preserves both physical line numbers. Every job keeps its real file name, dependency list, and translation unit. It inherits the [header checks and parser process](../watch/) from the previous experiment. No generated C++ file is rewritten.

## Measurement and limits

- 64 unchanged files from [Qt Declarative](https://github.com/qt/qtdeclarative/tree/75534f3e7fff24ed7ccb364e2ed9950a73da879f/src/quickcontrols/basic), pinned by [digest](inputs.json). Our [own CMake project](CMakeLists.txt) uses `qt_add_qml_module` under the URI `Igcc.Controls`. It adds six objects for the application and generated support code. The module and test executable are purpose-built. The timings do not cover the rest of Qt or Qt Creator.
- On Debian 13 amd64 with Qt 6.8.2, Ryzen 5 3600, C++17, Ninja `-j2`, mold, no PCH, unity build or object cache. Each run starts with a new build directory and fresh compiler processes. CMake configuration, verification, execution and cleanup are outside the clock. Filesystem reads can be warm.
- We swapped the C++ engine using the same driver, headers and linker for all four variants. Two live parsers, each initialized once, serve all 64 generated control objects. The other six objects use ordinary separate compiler processes. At `-O0 -g0` the median of four balanced runs with the **same trial binary** went from 34.183 to 15.884 s, a 2.15× gain. Against released igcc this is 2.00×. At `-O3 -g0` one run each took 54.003, 37.143, 39.522 and 20.894 s respectively. Treat this last comparison as a preliminary result.
- Every variant at the same optimization level had identical generated C++ hashes, 70 object hashes, Ninja dependency lists, linked executable and probe output. The [offscreen probe](probe.cpp) reads the 64 embedded resources, checks their digests against the pinned sources and creates `Action` and `Button` instances whose text is changed and read back. It does not exercise the full UI of every control.
- Before the application tests we timed a single serial group of six files, 5.020 to 1.835 s, then compared object, depfile and diagnostic bytes with released igcc. [45 boundary cases](boundary.py) cover C++17, 23 and 26. They include file names, source locations, malformed code, differing line counts, header substitution and recovery. 21 requests were refused, 21 compiled and three produced the same expected error as released igcc.

## Reproduce

For a quick offline audit from the repository root run `python3 -B next/experiments/qml/audit.py` and `python3 -B next/experiments/qml/chart.py`. To regenerate and verify inputs, get the pinned bare repository as in [the Qt survey](../../review/QT-GROUPS.md). The experiment uses the same private compiler tree as the [watch build](../watch/) with the temporary output paths below. The Qt development and runtime packages must provide Qt Quick, QML, Templates, Controls and the offscreen platform plugin.

```sh
q=next/experiments/qml
python3 -B "$q/inputs.py" --git "$trees/qtdeclarative.git" --extract "$CONTROLS"
bash "$q/build" "$WORK" "$WATCH_OUT" "$QML_OUT"
bash next/experiments/siblings/tune "$QML_OUT" "$WORK/bundle/distfiles" "$QML_OUT/bolt" prior
install -m700 next/lab/cxx "$QML_OUT/bolt/cxx"
cxx="$QML_OUT/bolt/cxx"
python3 -B "$q/screen.py" "$cxx" "$CONTROLS" screen.json
python3 -B "$q/boundary.py" "$cxx" boundaries.json
python3 -B "$q/app.py" "$cxx" "$CONTROLS" app.json.gz --count 64 --mode balanced --plain "$PLAIN_GCC_DIR"
python3 -B "$q/app.py" "$cxx" "$CONTROLS" optimized.json.gz --count 64 --mode group --level 3 --plain "$PLAIN_GCC_DIR"
```

## По-русски

**Чистая сборка тестового приложения с 64 настоящими компонентами Qt Quick заняла 15,88 с против 47,08 с у GCC и 31,80 с у выпущенного igcc.** Внутри одного опытного компилятора общий разбор ускорил сборку в 2,15 раза. По отношению к GCC 16.2 получилось 2,96 раза.

![Чистая сборка модуля Qt Quick](controls-ru.svg)

Из Qt взяли все 64 исходных QML-файла одной группы стиля Basic. Приложение для проверки написали отдельно. В начале сгенерированного C++ меняется комментарий с именем ресурса, а вслед за ним всегда подключается один и тот же тяжёлый заголовок. Теперь компилятор узнаёт эту пару строк и может разделить разбор заголовка между файлами. Код каждого компонента компилируется отдельно.

Время включает генерацию C++, компиляцию и линковку. Проверили все 70 объектов, зависимости, исполняемый файл, содержимое 64 ресурсов, создание и изменение свойств двух компонентов без экрана. При `-O0` провели четыре круга со сменой порядка. При `-O3` пока один круг. Везде два потока, без PCH, unity и кеша объектов.

В этом приложении 64 файла из 70 подходят для общего разбора. В полном плане Qt доля таких групп заметно ниже. Переносить полученное ускорение на весь Qt или на другой большой проект пока нельзя.
