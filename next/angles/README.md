# igcc-lab 0.5.1 lab6

**Reuse work across C++ files that include the same Qt header. Keep more files ready for the next edit without raising the number of build jobs.** Both changes are opt-in. The default compiler, system GCC and running services stay in place. [По-русски](#по-русски)

This experimental companion is for trusted local CMake/Ninja builds on Debian 13 amd64. It needs igcc 0.5.0 exp2 and replaces an older igcc-lab. Close older sessions before changing versions. Use a new build directory.

### Start with verification

Download the amd64 packages and matching checksum files for [igcc exp2](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2) and [igcc-lab lab6](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab6). From that directory, run

~~~sh
sha256sum -c igcc_0.5.0.exp2_amd64.deb.sha256 &&
  sha256sum -c igcc-lab_0.5.1.lab6_amd64.deb.sha256 &&
  sudo apt install ./igcc_0.5.0.exp2_amd64.deb ./igcc-lab_0.5.1.lab6_amd64.deb
igcc-lab --version
~~~

From the project root, add your usual Qt paths if required.

~~~sh
cmake -S . -B build-lab6 -G Ninja -DCMAKE_BUILD_TYPE=Debug \
  -DCMAKE_C_COMPILER=/usr/bin/igcc -DCMAKE_CXX_COMPILER=/usr/bin/ig++ \
  -DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/igcc-lab-launch \
  -DCMAKE_EXPORT_COMPILE_COMMANDS=ON -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON \
  -DCMAKE_UNITY_BUILD=OFF
igcc-lab-plan build-lab6
igcc-lab-plan build-lab6 --angles
igcc-lab edit build-lab6 -j2 --angles --overlap --check --report verified.json
~~~

Wait for the prompt, edit a function, save and press Enter. Repeat for other files. Enter `r` to clear state and rescan, or `q` to finish. Read the report with `igcc-lab-report verified.json --details`. Run `igcc-run ctest --test-dir build-lab6 --output-on-failure` if the project provides tests.

* **`--angles`** lets a source such as `a.cpp` start with `#include "a.h"` and share parsing through `#pragma once` followed by a literal `#include <QMetaType>` or `#include <QtCore/qstring.h>` in that header. The included bytes up to that point must match across the group. Search paths and compilation flags must match too. Macro includes, path traversal and comments inside the directive are outside this rule. The existing `--guards` covers a separate set of simple `#ifndef` guards.
* **`--extra-parsers N`** allows 0–8 extra idle slots after the first build. Use this when you switch between more files than the number of jobs and have memory to spare. Each parser may need hundreds of MiB and may have child processes. With `-j2 --extra-parsers 2`, up to four slots can retain state and at most two build jobs run. `--keep src/main.cpp` reserves another slot for one eligible file.
* **`--trim`** keeps one inactive copy per shared group after each build. This can free memory when several workers parsed the same headers in parallel. It preserves individual files and active edits. Switching between several files in the same group may take longer.
* `--overlap` can overlap assembly with compilation on edits. `--check` also runs ordinary compilation for comparison. It adds time. Keep it for validation. For measurements use a disposable build without it, record clean and edit time separately, repeat with identical inputs and alternate the order of the variants. Report any disagreement before relying on the output.

A session only helps while open. Close it before an external build, a toolchain change or reconfiguration. Do not modify sources during a build. To disable the experiment, exit and return to your usual build directory. To remove just the companion run `sudo apt remove igcc-lab`. The compiler remains installed.

### Rebuild from source

The matching source archive contains the upstream GCC 16.2.0 release, modified C/C++ units, runtime sources, build scripts and profiles. Use a fresh directory on a Linux filesystem without spaces. As a regular user with exp2, the [build prerequisites](https://github.com/russkiylis/igcc/blob/v0.5.1-lab6/next/BUILD.md), libssl-dev, CMake, Ninja and Python 3.11+ installed, run `JOBS=2 bash ./rebuild` from the extracted root. The package goes to `build/dist`. GCC checksums and BOLT notes contain absolute paths. Exact hash comparisons require the same tools and paths, including an initially absent `/work` in a disposable environment. The default build only writes in the extracted tree.

## По-русски

**Несколько файлов C++ могут вместе разобрать один и тот же заголовок Qt. Можно держать в памяти больше файлов между правками и сохранить прежнее число заданий сборки.** Обе возможности включаются отдельно. Системный GCC остаётся на месте. Фоновых служб нет.

Это экспериментальный пакет для локальных проектов на Debian 13 amd64. Он требует igcc 0.5.0 exp2 и заменяет предыдущую версию igcc-lab. Закрой старые сеансы. Используй отдельную папку сборки и только проекты, которым доверяешь.

### Первый запуск

Скачай пакеты amd64 и файлы контрольных сумм со страниц [exp2](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2) и [lab6](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab6). В каталоге загрузки выполни

~~~sh
sha256sum -c igcc_0.5.0.exp2_amd64.deb.sha256 &&
  sha256sum -c igcc-lab_0.5.1.lab6_amd64.deb.sha256 &&
  sudo apt install ./igcc_0.5.0.exp2_amd64.deb ./igcc-lab_0.5.1.lab6_amd64.deb
igcc-lab --version
~~~

В корне проекта выполни команды ниже. Если для Qt нужны дополнительные пути, укажи их как обычно.

~~~sh
cmake -S . -B build-lab6 -G Ninja -DCMAKE_BUILD_TYPE=Debug \
  -DCMAKE_C_COMPILER=/usr/bin/igcc -DCMAKE_CXX_COMPILER=/usr/bin/ig++ \
  -DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/igcc-lab-launch \
  -DCMAKE_EXPORT_COMPILE_COMMANDS=ON -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON \
  -DCMAKE_UNITY_BUILD=OFF
igcc-lab-plan build-lab6 --lang ru
igcc-lab-plan build-lab6 --angles --lang ru
igcc-lab edit build-lab6 -j2 --angles --overlap --check --report verified.json
~~~

Дождись приглашения, исправь функцию, сохрани файл и нажми Enter в терминале. Повтори с другими файлами. Команда `r` сбрасывает состояние и заново читает план, `q` завершает сеанс. Посмотри итоги через `igcc-lab-report verified.json --details --lang ru`. Если есть тесты, запусти `igcc-run ctest --test-dir build-lab6 --output-on-failure`.

* **`--angles`** пригодится, если `a.cpp` начинается с `#include "a.h"`, а в `a.h` сразу за `#pragma once` идёт, например, `#include <QMetaType>` или `#include <QtCore/qstring.h>`. Разобранное начало заголовка должно совпасть побайтно. Параметры и пути поиска тоже должны совпадать. Макросы, переходы в родительскую папку и комментарии внутри директивы под это правило не попадают. Для простых защит через `#ifndef` есть отдельный флаг `--guards`.
* **`--extra-parsers N`** оставляет от нуля до восьми дополнительных мест в памяти после первой сборки. Полезно, когда чередуешь много файлов. На один разбор могут уходить сотни МиБ, у процесса могут быть дочерние процессы. С `-j2 --extra-parsers 2` в памяти сохраняются до четырёх разборов. Одновременно идут максимум два задания сборки. С `--keep src/main.cpp` добавляется ещё одно место для выбранного файла, если он подходит.
* **`--trim`** оставляет одну свободную копию разбора на каждую общую группу. Помогает высвободить память после параллельной сборки. Индивидуальные разборы и активные правки сохраняются. Если часто переключаешься между файлами одной группы, пересборка может замедлиться.
* `--overlap` позволяет перекрыть по времени работу ассемблера и компилятора при правках. `--check` дополнительно запускает обычную компиляцию для сравнения. Оставь этот флаг при проверке. Для замеров убери его в отдельной тестовой сборке, повтори те же изменения в разном порядке запуска компиляторов и запиши время чистой сборки и правок отдельно. При расхождении результатов сначала разберись с ним.

Ускорение действует в открытом сеансе. Закрой его перед внешней сборкой, сменой компилятора или перенастройкой проекта. Во время сборки не меняй исходники. Чтобы вернуться к привычной сборке, выйди и открой её прежний каталог. Пакет удаляется командой `sudo apt remove igcc-lab`. Сам igcc останется.

### Сборка из исходников

В архиве есть исходный GCC 16.2.0, изменённые файлы C/C++, обвязка, скрипты и профили. Нужны exp2, [зависимости сборки](https://github.com/russkiylis/igcc/blob/v0.5.1-lab6/next/BUILD.md), libssl-dev, CMake, Ninja и Python 3.11 или новее. Распакуй архив в новую папку без пробелов на файловой системе Linux и запусти в ней `JOBS=2 bash ./rebuild` от обычного пользователя. Пакет появится в `build/dist`. GCC и BOLT записывают абсолютные пути в результат. Для побайтного сравнения нужны те же инструменты и пути, в том числе изначально отсутствующий `/work` в одноразовом окружении. По умолчанию сборка идёт внутри распакованной папки.
