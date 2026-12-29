# igcc-lab edit

**Reuse common C++ headers in Debug builds.** With `igcc-lab edit`, a file can reuse the work done for its neighbour even with `-g`. A file with its own include sequence keeps a separate parser. On a subsequent edit the optional `--overlap` can start the assembler early. No PCH, object cache or installed service is required. [По-русски](#по-русски)

This **Debian 13 amd64 preview** is for trusted CMake/Ninja projects. It needs igcc 0.5.0 exp2. Close old sessions before upgrading. Start with a fresh build directory. The [lab3 fix for a changed header symlink](https://github.com/russkiylis/igcc/tree/v0.5.1-lab3/next/experiments/search/) is included.

## Install and check

Download the amd64 packages and their checksum files from [igcc 0.5.0 exp2](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2) and [igcc-lab 0.5.1 lab4](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab4). If that version of igcc is installed, skip the first checksum and omit its package from the installation command.

```sh
sha256sum -c igcc_0.5.0.exp2_amd64.deb.sha256
sha256sum -c igcc-lab_0.5.1.lab4_amd64.deb.sha256
sudo apt install ./igcc_0.5.0.exp2_amd64.deb ./igcc-lab_0.5.1.lab4_amd64.deb
igcc-lab --version
igcc-lab demo --pairs 2
```

From your project directory, keep any extra Qt or toolchain settings you normally use. The example uses the Debug configuration so you can also check a debugging session.

```sh
cmake -S . -B build-edit -G Ninja \
  -DCMAKE_C_COMPILER=/usr/bin/igcc \
  -DCMAKE_CXX_COMPILER=/usr/bin/ig++ \
  -DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/igcc-lab-launch \
  -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON \
  -DCMAKE_UNITY_BUILD=OFF -DCMAKE_BUILD_TYPE=Debug
igcc-lab edit build-edit -j2 --check --verbose --report checked.json
```

Wait for the prompt. Save a change to a function body and press **Enter**. Change it again and press **Enter**. Try a second file. Use **r** followed by Enter to discard state and scan again. Press **q** then Enter, or send EOF, to finish. Run your own tests after the last edit.

```sh
ctest --test-dir build-edit --output-on-failure
igcc-lab edit build-edit -j2 --report session.json
```

Use `--check` on an unfamiliar project. It compiles each otherwise successful trial again and compares the object bytes, dependency file, diagnostics and exit code. On a mismatch the launcher retries the original command, reports a failure and ends the session. Fix compiler errors as usual in your editor. They are printed by the ordinary compiler and you can rebuild after fixing them. Once satisfied, drop `--check` to time normal use.

### Using an idle CPU

```sh
igcc-lab edit build-edit -j2 --overlap --check --report checked-overlap.json
```

After checking your project, omit `--check` for timing. Use a new filename for each report. The default is sequential compiler and assembler execution. With `--overlap`, an individual file or an active nested header can feed the assembler before the compiler finishes. The stream is checked against the completed private assembly file before publication. A different file, warning, changed output or unsuitable state can require the ordinary compiler. No extra process is started at `-j1`, on the first build or when another slot is already busy. A second job can still arrive after streaming begins. Leave this option off to avoid extra CPU use on a busy machine. The buffer limit is 192 MiB per stream.

### What gets reused

- **Groups** share a supported opening include, a nested header or the initial Qt Quick header in generated QML code. `--minimum 3` sets the group threshold. Group sharing with `-g`, `-g1`, `-g2`, `-ggdb` and DWARF 4 or 5 is available in `edit`. With `-g3` only individual files are eligible. The older `igcc-lab build` command supports `--interactive` for repeated grouped builds without debug symbols.
- **Individual files** can keep their own leading block of simple includes. These are ordinary `.cpp` files outside the build directory with exactly one eligible CMake command and output. A full debug build can qualify for this path. Supported debug selectors include `-g`, `-g1` through `-g3`, `-ggdb`, `-gdwarf-4` and `-gdwarf-5`. Header state is never reused by a different single file. `edit` is interactive automatically.
- **The first edit has a cost.** A clean first build leaves new single-file objects to the configured compiler. Rebuilding an existing file prepares its parser. Repeated edits can then benefit. With `-j2`, at most two new individual states are admitted per round and two slots are available. Each can retain hundreds of MiB. A new file may replace an older state. Some grouped headers can retain a second, deeper state.
- **Ordinary compilation** handles unsupported invocations, including older compiler selections, PCH, LTO, unusual dependency options or diagnostics. An input or toolchain must stay stable during a compilation. If a change to include search paths, links or generated headers does not cause Ninja to request a rebuild, the compiler has no chance to check it. Rebuild affected targets explicitly or start clean. Never build the same directory concurrently.

### Timing and reports

Use `--target name` to restrict a build. A separate CLion, Qt Creator or VS Code profile can use the CMake options above. Start the session in a terminal. The IDE build button and ordinary `cmake --build build-edit -j2` outside a session use the configured compiler. Compare the same edits in separate trees with identical options, linkers and job counts. Alternate their order. For clean builds, clean each tree before each timed command. A no-op run measures scheduling overhead.

```sh
cmake --build build-edit --target clean -j2
time cmake --build build-edit -j2
cmake --build build-edit --target clean -j2
time igcc-lab edit build-edit -j2 --report clean.json </dev/null
```

Redirecting input from `/dev/null` closes the edit session at its first prompt. `served` counts accepted objects, `reused` counts those that needed no parser setup, `verified` counts checked results and `direct` counts forwarded launcher requests. Some commands bypass the launcher. `--report` needs a new file. After each interactive step the private JSON file contains durations in nanoseconds, counts, fallback reasons and hashes. The last snapshot also records shutdown time. It excludes paths, arguments, code and diagnostic text. Nothing is uploaded. For successful streamed compiles `early_bytes` is how much was sent before the compiler reported completion and `bytes` is the total. `compare_ns` is already part of `assemble_ns`. To total build time, add `steps[].ns` and `close_ns`. For perceived latency include startup and reporting as well.

Finish all sessions before removal. Clear the launcher in the CMake profile with `cmake -S . -B build-edit -DCMAKE_CXX_COMPILER_LAUNCHER=` or discard the test tree. Then `sudo apt remove igcc-lab` leaves the base compiler installed.

[Full measurements and limits](https://github.com/russkiylis/igcc/blob/v0.5.1-lab4/next/debug/RESULTS.md) · [Using the compiler in an IDE](https://github.com/russkiylis/igcc/blob/v0.5.1-lab4/docs/QUICKSTART.md)

### Rebuild from source

The matching source archive contains GCC, patches, profile inputs, the client and the full package recipe. Use a clean Debian 13 amd64 environment with igcc exp2 and the tools in `next/BUILD.md`, including LLVM 19 with BOLT and `libssl-dev`. As a regular user run `sha256sum -c SHA256SUMS` then `JOBS=2 bash rebuild`. Use a new build path without spaces. Different build paths and native linking can change binary hashes.

## По-русски

**В отладочной сборке несколько файлов теперь могут использовать один разбор общих заголовков.** Это работает в `igcc-lab edit` с `-g`, `-g1`, `-g2`, `-ggdb`, DWARF 4 и 5. Для `-g3` компилятор сохраняет состояние только для одного файла. PCH и кеш объектов не нужны. Пакет для Debian 13 amd64 ставится отдельно, рядом с igcc 0.5.0 exp2.

1. Скачай пакеты amd64 и их контрольные суммы со страниц [igcc exp2](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2) и [igcc-lab lab4](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab4). Команды установки и настройки CMake приведены в начале страницы. При обновлении закрой старые сеансы и начни с новой папки сборки.
2. Для CLion, Qt Creator и VS Code удобно завести отдельный профиль CMake с теми же параметрами. Не забудь свои пути к Qt. В терминале проекта запусти `igcc-lab edit build-edit -j2 --check --verbose --report checked.json`. Дождись приглашения. Измени функцию в одном файле, сохрани, нажми **Enter**. Повтори со второй правкой. Сбросить состояние можно через **r**, закончить через **q**. После этого запусти тесты проекта.
3. Сначала `--check` проверяет результат дополнительной компиляцией. При расхождении обычный компилятор пересоберёт файл, а проверка завершится с ошибкой. Если ошибся ты в самом C++, увидишь привычное сообщение GCC. Исправь код и снова нажми Enter. Для замеров убери `--check` и дай отчёту новое имя.
4. Для разовой чистой сборки с поддержкой Debug выполни `igcc-lab edit build-edit -j2 --report clean.json </dev/null`. Из-за перенаправления ввода сеанс завершится сразу после сборки. Для сравнения используй `cmake --build build-edit -j2`. Перед каждым замером выполняй `cmake --build build-edit --target clean -j2`. Повтори несколько раз в разном порядке. Сохраняй одинаковые флаги, число потоков и линковщик. Кнопка сборки IDE вне сессии выполняет обычную сборку.

**Если есть свободное ядро**, попробуй `igcc-lab edit build-edit -j2 --overlap --check --report checked-overlap.json`. После проверки убери `--check` и смени имя отчёта. На некоторых правках ассемблер начинает работу до завершения компиляции. Перед выдачей результата переданный текст сверяется с итоговым временным файлом. В отчёте `early_bytes` показывает, сколько байт успели передать до ответа компилятора, а `bytes` — общий размер. Время сверки `compare_ns` уже входит в `assemble_ns`.

По умолчанию этот режим выключен. На первой сборке, при `-j1` и при уже занятом втором месте он не включается. Другое задание может прийти позднее, и тогда процессы разделят доступное время процессора. На буфер может уйти до 192 МиБ. Для постоянно загруженной машины начни без `--overlap`.

Первая правка часто окупает только подготовку. При `-j2` доступно два места для состояния компилятора. В каждом могут оставаться сотни мегабайт. Для нового одиночного файла на чистой сборке разбор не сохраняется. Следующая компиляция может подготовить его для дальнейших правок. Файлы с неподдерживаемыми флагами собираются обычным способом. Не меняй исходники во время самой компиляции. Не запускай вторую сборку в той же папке. После смены путей или добавления заголовка, о котором Ninja ещё не знает, пересобери затронутые цели.

В отчёте `served` показывает число принятых объектов, `reused` — сколько раз удалось обойтись без подготовки, `verified` — сколько проверено, `direct` — сколько запросов перенаправлено обычному компилятору. Время указано в наносекундах. Сложи `steps[].ns` и `close_ns`, чтобы получить время работы без пауз на редактирование. Отчёт обновляется после каждого шага. В нём остаются коды, причины отказа и контрольные суммы. Текст ошибок виден в терминале. Отчёт никуда не отправляется.

[Замеры и ограничения](https://github.com/russkiylis/igcc/blob/v0.5.1-lab4/next/debug/RESULTS.md#по-русски) · [Основное руководство](https://github.com/russkiylis/igcc/blob/v0.5.1-lab4/GUIDE.ru.md)

Для удаления закрой сессию, убери запускатель из профиля CMake через `cmake -S . -B build-edit -DCMAKE_CXX_COMPILER_LAUNCHER=` и выполни `sudo apt remove igcc-lab`. Базовый igcc останется установленным.

Для сборки самого пакета распакуй архив исходников в новую папку с простым путём без пробелов. В подготовленном окружении Debian с igcc exp2, LLVM 19, BOLT и `libssl-dev` запусти от обычного пользователя `sha256sum -c SHA256SUMS`, затем `JOBS=2 bash rebuild`. Список зависимостей есть в `next/BUILD.md`. Хеш локально собранного бинарника может отличаться от опубликованного.
