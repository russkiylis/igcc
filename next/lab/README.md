# igcc-lab for Debian 13 amd64

**Find repeated C++ header work in your own CMake project and time it without replacing your compiler.** The scanner reads the compilation database and source prefixes locally. The benchmark compiles one selected group with and without sharing parsed headers, then checks every object, dependency file and diagnostic stream against released igcc. Trial outputs are discarded.

[Русский](#igcc-lab-для-debian-13-amd64) · [How the compiler works](../experiments/nested/) · [Rebuild research](../experiments/functions/)

## Install and try it

Use the matching amd64 packages from [GitHub Releases](https://github.com/russkiylis/igcc/releases). If needed, change the file names below to the ones you downloaded. Installing the base package can upgrade an older igcc. The lab adds a single public command, `igcc-lab`. Neither package takes over the system GCC.

```sh
sudo apt install ./igcc_0.5.0.exp2_amd64.deb ./igcc-lab_0.5.1.lab1_amd64.deb
igcc-lab demo --output demo.json
```

The demo builds six temporary C++20 files using the standard library. No Qt installation, compiler cache or precompiled header is required for the demo.

## Use a real project

1. Ask CMake for a compilation database. Keep the project's normal flags. For example, run `cmake -S . -B build -DCMAKE_EXPORT_COMPILE_COMMANDS=ON` for an existing Ninja or Makefiles tree. If the project needs generated headers, run its normal build first.
2. Run `scan`. It never executes the commands from the database. Use `--list` to display paths locally and choose a group ID. An ID is tied to the source paths, options and prefixes. Rescan after changes.
3. Benchmark a **trusted project only**. Keep all sources, headers, generated files and include paths unchanged during the comparison. The default is the largest group, up to six files. For example, supply the ID from step 2 as `--group <id>`. The benchmark runs one compile at a time.

```sh
igcc-lab scan build/compile_commands.json --output scan.json
igcc-lab scan build/compile_commands.json --list
igcc-lab bench build/compile_commands.json --files 6 --pairs 4 --output run.json
```

Every pair uses the same experimental GCC 16.2 engine with sharing off and on, alternating order. The time includes starting the compiler, setting up the shared prefix, running the assembler and ordinary retries after a refusal. Compare the two median times. A ratio of 1.50× means 33% less elapsed time. A ratio below 1 means a slowdown. A separate run with released igcc checks byte equality. Optional `--system-gcc` adds one timing for `/usr/bin/g++`. This other compiler may use a different version or produce different output.

These are **serial object builds for one selected group**. Project configuration, other targets, scheduling, generated code and linking are excluded. A large group can still show little gain if most work happens after the common header. The static upper bound counts repeated prefixes after one setup per group. It says nothing about seconds saved. No daemon remains running and no permanent cache is created.

### Which files qualify?

- The current scanner accepts common GCC-style CMake invocations with absolute `.cpp` paths in the same directory and matching options. It discards duplicate source paths. It accepts a limited set of switches, including ISO and GNU C++ standard options. Unsupported commands such as compiler launchers, response files, explicit PCH, plugins, LTO and debug info are skipped. It does not silently remove debug info. The underlying released compiler stays available for these modes.
- In a `literal` group each source begins with the same quoted local include, possibly after identical simple comments. A `nested` group begins with a file's own header such as `view.h` in `view.cpp`. The header begins with `#pragma once` and a matching quoted local include. Membership does not guarantee a valid checkpoint.
- The temporary build uses the bundled driver, a controlled environment, absolute source paths, a private target name and `-MD` dependencies. It never invokes a shell command from the database. The project needs its real include paths in the database. Do not use a tree containing implicit precompiled headers, time-dependent generators or custom build hooks as a reference.
- `--output` creates a new private JSON file with timings, counts and hashes. Source paths, flags and raw diagnostics are omitted from that file. Existing reports are never overwritten. Errors are shown locally. No data is uploaded by the tool.

### Removal and source

```sh
sudo apt remove igcc-lab
```

This removes the companion. Base igcc and your own JSON reports remain. To rebuild the lab, extract its matching source archive and follow the build dependencies in `next/BUILD.md`, including LLVM BOLT 19. Use Debian 13 amd64 with the matching igcc package and Python 3.11 or newer. From the extracted root run `sha256sum -c SHA256SUMS`, then `JOBS=2 bash rebuild` as a regular user. Use a fresh path without spaces. The script builds in `build/` and places the package in `build/dist/`. It uses the recorded amd64 compiler profiles from exp2. Build paths and tool versions can change binary hashes. See the bundled notices and source files for license terms.

# igcc-lab для Debian 13 amd64

**Найди повторяющийся разбор заголовков в своём CMake-проекте и измерь его стоимость.** Менять рабочий компилятор в IDE не придётся. Утилита читает базу команд и начала исходников на твоём компьютере. Для выбранной группы она проверяет обычную сборку и сборку с повторным использованием уже разобранных заголовков. Объекты, списки зависимостей и сообщения сравниваются с выпущенным igcc. Временные результаты удаляются.

## Установка и проба

Скачай два пакета для amd64 из [релизов](https://github.com/russkiylis/igcc/releases). Если имена отличаются, подставь имена скачанных файлов. Установка базового пакета может обновить старую версию igcc. Дополнение добавляет одну пользовательскую команду `igcc-lab`. Системный GCC остаётся на месте.

```sh
sudo apt install ./igcc_0.5.0.exp2_amd64.deb ./igcc-lab_0.5.1.lab1_amd64.deb
igcc-lab demo --output demo.json
```

Для пробы утилита сама создаст шесть временных файлов на C++20 и соберёт их со стандартной библиотекой. Qt, кеш компиляции и предварительно скомпилированные заголовки для этого не нужны.

## Твой проект

1. Попроси CMake записать команды сборки. Для уже настроенного каталога Ninja или Makefiles подойдёт `cmake -S . -B build -DCMAKE_EXPORT_COMPILE_COMMANDS=ON`. Сохрани обычные флаги проекта. Если нужны сгенерированные заголовки, сначала выполни обычную сборку.
2. Запусти `scan`. Он не выполняет команды из базы. Ключ `--list` выводит пути на экран и помогает выбрать идентификатор группы. Он зависит от путей, параметров и начала файлов. После изменений повтори сканирование.
3. Запускай `bench` только на **доверенном проекте**. До окончания сравнения оставь неизменными все исходники, заголовки, сгенерированные файлы и каталоги поиска. По умолчанию берётся самая большая группа, до шести файлов. Другую группу можно выбрать через `--group <идентификатор>`. Одновременно компилируется один файл.

```sh
igcc-lab scan build/compile_commands.json --output scan.json
igcc-lab scan build/compile_commands.json --list
igcc-lab bench build/compile_commands.json --files 6 --pairs 4 --output run.json
```

В каждой паре используется один и тот же опытный GCC 16.2 с отключённым и включённым повторным использованием заголовков. Порядок чередуется. Время включает запуск компилятора, подготовку общего состояния, ассемблер и повторные попытки после отказа. Сравниваются медианы времени. Коэффициент 1,50× означает сокращение времени на треть. Коэффициент меньше единицы означает замедление. Ещё один прогон на выпущенном igcc проверяет побайтовое совпадение. Ключ `--system-gcc` добавляет один замер на `/usr/bin/g++`. У системного компилятора могут быть другая версия и другие результаты.

Это время **последовательной сборки объектов одной группы**. Сюда не входят конфигурация, остальные цели, планировщик, генерация кода и линковка. Даже большая группа может почти ничего не выиграть, если основная работа идёт после общего заголовка. При сканировании считается максимум повторов после первого разбора каждой группы. Из него нельзя предсказать выигрыш в секундах. После работы не остаётся фоновой службы или постоянного кеша.

### Где сработает

- Поддерживается часть типичных команд CMake для GCC с абсолютными путями к `.cpp`. Группа должна находиться в одной папке и собираться с одинаковыми флагами. Повторные записи одного исходника исключаются. Утилита распознаёт в том числе флаги стандартов ISO и GNU C++. Обёртки компилятора, файлы ответов, явно заданные PCH, плагины, LTO и отладочная информация пока исключаются. Отладочные флаги не удаляются ради замера. Выпущенный компилятор остаётся доступен для обычной работы.
- В группе `literal` файлы начинаются с одного и того же локального заголовка в кавычках. Перед ним допускаются одинаковые простые комментарии. В группе `nested` каждый файл начинает со своего заголовка, например `view.cpp` с `view.h`. В этом заголовке сначала идут `#pragma once` и общий локальный заголовок в кавычках. Окончательное решение о возможности продолжить разбор принимает сам компилятор.
- Для замера используются отдельный драйвер, фиксированное окружение, абсолютные имена исходников, временная цель и зависимости с `-MD`. Команды из базы не передаются оболочке. Пути к заголовкам должны быть явно записаны. Дерево со скрытыми PCH, меняющимися генераторами или нестандартными обработчиками сборки не подходит для контрольного сравнения.
- `--output` создаёт новый закрытый JSON с временами, счётчиками и хешами. В него не записываются пути к исходникам, флаги и текст диагностики. Существующий файл не перезаписывается. Ошибки показываются локально. Утилита ничего не отправляет в сеть.

## Удаление и сборка пакета

```sh
sudo apt remove igcc-lab
```

Базовый igcc и твои JSON-отчёты останутся. Для сборки дополнения распакуй соответствующий архив исходников. Зависимости перечислены в `next/BUILD.md`, включая LLVM BOLT 19. Нужны Debian 13 amd64, соответствующий пакет igcc и Python 3.11 или новее. Из корня распакованного архива запусти `sha256sum -c SHA256SUMS`, затем `JOBS=2 bash rebuild` от обычного пользователя в новом каталоге без пробелов. Скрипт собирает в `build/` и кладёт пакет в `build/dist/`. Используются записанные профили exp2 для amd64. Пути и версии инструментов могут влиять на хеши бинарников. Условия лицензирования перечислены в уведомлениях и исходных файлах.
