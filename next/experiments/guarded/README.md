# Sharing a Qt include across private header guards

**Compiling 12 unmodified Qt Quick Templates sources took 35.20 s with shared parsing, 44.46 s with ig++ exp2 and 62.55 s with GCC 16.2 in Debug.** The gain from sharing alone is visible in the bottom two rows. Both use the same experimental compiler. [По-русски](#по-русски) · [Recorded inputs and results](results/)

![Twelve individual object compilations including parser setup](templates-en.svg)

### How the compiler does it

Each source starts with its own header. For example, [BusyIndicator](https://github.com/qt/qtdeclarative/blob/75534f3e7fff24ed7ccb364e2ed9950a73da879f/src/quicktemplates/qquickbusyindicator_p.h) and [ProgressBar](https://github.com/qt/qtdeclarative/blob/75534f3e7fff24ed7ccb364e2ed9950a73da879f/src/quicktemplates/qquickprogressbar_p.h) each use a different empty macro to prevent repeated inclusion. Both include `qquickcontrol_p.h` before their own declarations.

1. The [lexer](guarded-cut.inc) recognizes a narrow [layout](guards.inc) and saves the live state immediately after the first nested include. These Qt runs shared 1,162,528 parser tokens. All twelve source bodies still went through compilation.
2. [Symbol lookup](symbols.inc) records whether the first guard was consulted while preprocessing the common subtree. Switching is refused if that happened or the new guard already exists, even as an undefined identifier.
3. A child process checks the actual [conditional frame](conditional.inc), transfers the empty macro and updates the header, dependencies and line information. The old macro can still be used by subsequent source code. A later `#undef` can enable another inclusion.
4. The [source transformation](prepare.py) modifies private copies of `libcpp/lex.cc`, `files.cc`, `symtab.cc` and `directives.cc`. No precompiled headers, unity, object cache or changes to Qt are required.

### What we measured

| Compiler mode | -O0 -g (s) | -O0 -g0 (s) |
|---|---:|---:|
| GNU GCC 16.2 | 62.546 | 54.762 |
| ig++ exp2 | 44.458 | 36.505 |
| Trial, independent | 46.867 | 38.868 |
| Trial, shared | 35.196 | 27.049 |

One worker on a Ryzen 5 3600, Debian 13 amd64, C++17, Qt 6.8.2. Each cell is the median of [four rotated orders](time_qt.py) after warm-up. Compilation includes initial parser setup, the processes that compile each file, assembly and dependency generation. The identical moc outputs were prepared before timing. No CMake configuration, link or edit time is included. Each timed object, dependency file and diagnostic stream matched the GNU control byte for byte. The three-file pilot is separate.

The independent prototype has no final BOLT pass and costs more than exp2 here. Sharing saves **24.90%** with `-g` and **30.41%** with `-g0` against that same prototype. Against exp2 the savings are **20.83%** and **25.90%**. In Debug the shared parent reported about 425 MiB resident. Several concurrent parents can be expensive.

The [static survey](survey.py) found 483 candidates in 80 additional groups among 8,691 C++ commands. Those files accounted for 8.56% of the archived sum of ig++ task times. Some will be refused at runtime. That share does not predict a whole-build speedup.

### Limits and replay

This **fixed-input experiment** couples the lab4 C++ parser to the [earlier launcher](../../launch/) file tracker. Header search paths and inputs must remain immutable throughout a run. This binary does not have the [resolved system path fix](../search/) from lab4. It also targets guards instead of the existing nested `#pragma once` path. Neither the compiler nor the planner in the published package changed.

[296 requests](probe.py) cover six flag sets, both header suffixes, diagnostics, token pasting, repeated inclusion, macro history and refusal paths. There were 129 successful compilations, 12 expected errors and 155 refusals without outputs. An additional test forces a warning in the shared prefix and verifies the direct path. No finite sample establishes general C++ equivalence.

```sh
python3 -B next/experiments/guarded/test_guarded.py
python3 -IB next/experiments/guarded/survey.py
python3 -B next/experiments/guarded/verify_guarded.py
python3 -B next/experiments/guarded/chart.py
```

To re-create the inputs, [qt_inputs.py](qt_inputs.py) takes a local qtdeclarative Git directory at the pinned revision and an empty destination. The [build script](build) expects the existing experimental native build, watch, editor, launch and DWARF stages in that order, then a new destination. The verifier accepts `--source GNU_TREE --fast LAUNCH_STAGE` for source reconstruction. Only hashes and measurements are committed for external projects.

## По-русски

**В Debug 12 файлов Qt Quick Templates собрались за 35,20 с с общим разбором, за 44,46 с на ig++ exp2 и за 62,55 с на GCC 16.2.** Чистый эффект общего разбора виден в двух нижних строках. В них использован один и тот же опытный компилятор.

![Время получения 12 объектных файлов с учётом подготовки парсера](templates-ru.svg)

Например, у BusyIndicator и ProgressBar разные заголовки и разные защитные макросы. В обоих сразу после `#define` подключается тяжёлый `qquickcontrol_p.h`. Сохраняем состояние сразу после этого вложенного заголовка. В общем участке оказалось 1 162 528 токенов. Дальше каждый файл получает собственный процесс, свой макрос, путь, номера строк и зависимости. Его объявления и функции компилируются полностью.

Риск возникает, когда общий заголовок сам спрашивает, определён ли макрос первого файла. Тогда условные ветки могут дать разные результаты. Поэтому отслеживаем обращения к старому имени и отказываемся от переключения, если оно встречалось или новое имя уже известно препроцессору. Проверяем, что ветка `#ifndef` открыта и определение пустое. Учитываем и возможность повторного подключения после `#undef`.

Замеряли на одном рабочем процессе Ryzen 5 3600, Debian 13 amd64, C++17, Qt 6.8.2. Взяли медиану четырёх серий с разным порядком запуска. Время охватывает подготовку парсера, компиляцию, ассемблирование и запись зависимостей. Результаты moc подготовили заранее. Линковку и пересборки здесь не измеряли. Объекты, зависимости и диагностика совпали с GNU побайтно. PCH, unity и кеш готовых объектов отключены.

В опытном компиляторе ещё нет финальной оптимизации BOLT. Без совместного разбора он оказался медленнее обычного ig++. Общий разбор сократил время на **24,90%** с `-g` и на **30,41%** с `-g0` относительно того же прототипа. Относительно exp2 выигрыш составил **20,83%** и **25,90%**. Родительский процесс в Debug занимал около 425 МиБ резидентной памяти.

Из 8 691 команды Qt мы нашли ещё 483 кандидата в 80 группах. На них пришлось 8,56% суммы времени отдельных команд ig++ по прежним замерам. Реальная доля ускорения всего проекта пока неизвестна. Часть запросов препроцессор отклонит.

**Только для опыта с неизменяемыми входными файлами.** Взяли парсер C++ из lab4 и старую реализацию слежения за файлами из launch. В ней ещё нет исправления для смены пути к системному заголовку через симлинк. Этот прототип заменяет обработку вложенного `#pragma once` обработкой макросов. В опубликованный пакет он не входит.

Из 296 отдельных запросов 129 успешно скомпилировались, 12 выдали ожидаемые ошибки и 155 вернули отказ без выходных файлов. Отдельно проверили предупреждение внутри общего заголовка. Команды выше проверяют исходные данные, серии и графики локально.
