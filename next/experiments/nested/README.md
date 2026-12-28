# Sharing headers one level below the main source

[По-русски](#по-русски) · [Measurements](results/) · [Reproduce](#reproduce)

**17.211 s → 11.484 s for a clean two-job build of sdktool**, a standalone application from Qt Creator 16.0.1. The compiler finds an opportunity even when each `.cpp` starts with a different header. The measurement includes CMake's build command, Ninja, Qt's code generation, both compiler processes, the static archive and the final link. This is an isolated experiment on amd64, separate from the Debian package.

![Whole sdktool application and individual object groups](build-en.svg)

### A concrete example

`addkitoperation.cpp` includes `addkitoperation.h`. Another source, `rmkitoperation.cpp`, includes `rmkitoperation.h`. Both private headers start with the same comments, `#pragma once` and `#include "operation.h"`. The earlier [single-header experiment](../siblings/) could not share this work because the first includes in the main files differ.

This version suspends the C++ parser after processing `operation.h`, while the private header and the main file are still active. A child process switches **both** inputs, preserves the location of the include, updates line maps and dependencies, and resumes the normal compiler. It rejects ambiguous file-table entries. Clearing a file's use count alone would still make `cpp_included` report the old file. The old lookup is removed while the previous allocation stays alive until process exit. A test then includes that old header explicitly to check it still works.

### How to read the timings

The source is the unchanged [Qt Creator v16.0.1](https://github.com/qt-creator/qt-creator/tree/v16.0.1/src/tools/sdktool) archive. Each side uses the **same GCC 16.2 research binary**, before BOLT, on a Ryzen 5 3600 under Debian 13. Each number is a median of four runs, alternating which side goes first in each pair. No PCH, unity, object cache or prior running compiler. The Linux filesystem cache was left alone.

- **Complete application.** Fresh build directories with the upstream CMake project, Qt 6.8.2, C++20, `-O0 -g0`, Ninja `-j2` and mold. The timer starts after configuration and includes starting and stopping the two compiler sessions. The first 17 matching sources use the experimental path. Eight other commands use the normal compiler, including two moc objects. All 25 objects, Ninja dependency lists, the static library, the executable and its `--help` output matched in every pair and a separate exp2 control run (15.359 s). This smoke test does not exercise every sdktool operation.
- **Object groups.** A separate serial replay of commands from the [IDE build plan](../../../releases/0.4.0/github/plans/ide-gcc/), with original language and optimization flags, paths redirected to the test directory and dependency files requested. The total includes one initial parse. All 33 objects, raw dependencies and diagnostics matched in both modes and exp2. No request fell back. Eight Utils files and eight C++ library files were taken in sorted order from their groups.
- **Scope.** This is one utility within Qt Creator and a few groups of objects. A time for a full build of the IDE with this technique is still unknown.

| Object group | Shared include | Tokens before split | First parse, ms | Parent RSS | Speedup |
|---|---|---:|---:|---:|---:|
| sdktool | `operation.h` | 883,017 | 879 | 266 MiB | 2.59× |
| Utils | `utils_global.h` | 224,961 | 200 | 82 MiB | 1.13× |
| C++ | `CPlusPlusForwardDeclarations.h` | 225,346 | 201 | 82 MiB | 1.29× |

The shared header in sdktool includes QStringList and QVariant. The difference in setup cost explains why the **number** of possible matches alone is a poor predictor of time saved. The [static survey](qtcreator.json) found 1,269 suitable-looking commands among 3,039 C++ commands for source files. Counting one setup per group leaves 654 possible subsequent uses. Counting two leaves 486. These counts include untested inputs. They are not a forecast for the IDE.

### Safety and open questions

This prototype only handles a narrowly specified pattern. Source and header basenames must match. The header must have a `#pragma once` guard and a single leading quoted local include. The two outer files may vary beyond the split, under otherwise identical flags and immutable filesystem inputs. It assumes a private tree, an unmodified toolchain and an isolated environment. Debug info, modules, unusual include paths, changing search directories and arbitrary pragma state are outside the test. The controller is built for these tests only. Do not point it at a live workspace.

[The checks](probe.py) cover 44 requests including repeated includes, later inclusion of the previous header, variable filename lengths, a symlink, changed prefixes, file macros, warnings, compiler errors and recovery. We obtained 24 exact matches including three compilation errors, and 20 refusals. The real build fails the test on a refusal. An integration must rerun an unsupported command normally. A successful corpus is not a proof of correctness for other software.

## По-русски

**Чистая сборка sdktool сократилась с 17,211 до 11,484 с** на двух потоках. Это самостоятельная утилита из Qt Creator 16.0.1. Проверяли её исходный проект CMake. Эксперимент собран отдельно от опубликованного пакета.

![Целая утилита и отдельные группы объектов](build-ru.svg)

### Что происходит внутри

Файл `addkitoperation.cpp` первым делом включает `addkitoperation.h`, а `rmkitoperation.cpp` включает `rmkitoperation.h`. Эти строки разные, поэтому [предыдущий подход](../siblings/) упускает возможность сэкономить время. Заглянем на один уровень глубже. Оба заголовка начинаются с одинакового комментария, `#pragma once` и включения `operation.h`.

Компилятор разбирает `operation.h` и останавливается, пока в стеке открыты исходник и его частный заголовок. Дочерний процесс выбирает новую пару файлов, сохраняет позицию включения, меняет карты строк и зависимости. Затем каждый исходник отдельно проходит оставшиеся стадии GCC. При смене пары прежний заголовок нужно исключить из истории поиска. Просто сбросить счётчик недостаточно. Одна из проверок явно включает старый заголовок ещё раз и сравнивает результат.

### Как считали

В каждой паре работал один и тот же опытный GCC 16.2 до BOLT под Debian 13 на Ryzen 5 3600. Приведены медианы четырёх запусков каждого варианта. Порядок меняли в каждой следующей паре. Все начинали без PCH, unity, кеша объектов и запущенного компилятора. Файловый кеш Linux не сбрасывали.

- **Вся программа.** После настройки нового каталога измеряли `cmake --build` с Ninja `-j2`, Qt 6.8.2, C++20, `-O0 -g0` и mold. Время включает создание и завершение двух рабочих процессов, генерацию кода Qt, компиляцию, сборку статической библиотеки и линковку. Общий разбор сработал в 17 командах. Ещё восемь, включая два объекта moc, прошли обычным путём. Сверили все 25 объектов и списки зависимостей Ninja, статическую библиотеку, исполняемый файл и вывод `--help`. Совпадение получили для каждой пары и в отдельном запуске exp2 за 15,359 с. Проверяли запуск справки. Функциональность всех команд утилиты в опыте не проверялась.
- **Отдельные объекты.** Воспроизвели команды из плана сборки IDE последовательно, с исходными настройками языка и оптимизации. Изменили пути для временного дерева и запросили файлы зависимостей. Учли начальный разбор заголовка. Для двух библиотек взяли первые восемь файлов в алфавитном порядке из каждой группы. Все 33 объекта, файлы зависимостей и сообщения совпали внутри каждой пары и с exp2. Отказов в этих замерах не было.
- **Границы результата.** Время сборки всей IDE с этой технологией пока неизвестно. Последовательные замеры отдельных объектов нельзя складывать с результатом параллельной сборки приложения.

У `sdktool` начальный разбор занимает около 879 мс. В двух других группах он занимает около 200 мс. Поэтому даже большая группа с общим началом может дать скромную экономию. [В плане Qt Creator](qtcreator.json) из 3 039 команд для исходных файлов C++ нашлось 1 269 с подходящей формой. Если убрать по одной начальной компиляции из каждой группы, останется 654 возможных повтора. Если убрать по две, останется 486. В это число входят и непроверенные команды.

### Что пока нельзя

Прототип требует одинаковую основу имени у пар `.cpp` и `.h`, фиксированные флаги и неизменяемое дерево входов. Частный заголовок должен начинаться с `#pragma once` и одного обычного включения в кавычках. Ограничения касаются и отладочной информации, модулей, нестандартных путей и прагм. Не запускай его на рабочем дереве, которое меняется во время компиляции.

В [наборе проверок](probe.py) 44 запроса. Из них 24 точных совпадения, включая три ошибки компиляции, и 20 отказов. Проверили смену длины имени, повторное включение, символьную ссылку, разный текст до границы, макросы файлов, предупреждения и восстановление после ошибок. В проверке полной сборки отказ останавливает эксперимент. Для практической интеграции потребуется безопасный возврат к обычной компиляции.

## Reproduce

Verify the recorded data from the repository root with Python 3.11 or newer. Эти проверки работают без компилятора и архива Qt Creator.

~~~sh
dir=next/experiments/nested
python3 -B "$dir/test_scan.py"
python3 -B "$dir/test_evidence.py"
python3 -B "$dir/verify_nested.py"
python3 -B "$dir/chart.py"
~~~

For new measurements use the same [private build tree and pinned archive](../siblings/#reproduce). This experiment needs the Linux amd64 Qt 6 SDK layout, CMake, Ninja, mold and Python. The archive is the upstream `v16.0.1` tarball, verified before use. The final command checks the recorded input choices and compiler changes against the original material.

~~~sh
set -eu
dir=$PWD/next/experiments/nested
out=$work/measured-nested
tool=$work/nested/cxx
ref=/usr/lib/igcc/toolchains/16/bin/g++
mkdir "$out"
bash "$dir/../siblings/build" "$work" "$work/nested" --banner --large --nested
python3 -B "$dir/probe.py" "$tool" "$ref" "$out/probe.json"
for name in sdk utils cpp; do
    count=8
    if [ "$name" = sdk ]; then count=17; fi
    python3 -B "$dir/trial.py" "$tool" "$ref" "$archive" "$out/$name.json" \
        --group "$name" --count "$count" --rounds 4
done
python3 -B "$dir/sdktool.py" "$tool" "$ref" "$archive" "$out/cmake.json" --rounds 4
python3 -B "$dir/verify_nested.py" --archive "$archive" --source "$work/src-igcc"
~~~
