# igcc-lab build for CMake and Ninja

**Reuse a C++ header parse across real compiler invocations in your build.** Your project still produces one object and one dependency file per translation unit. You can check every accelerated output against a fresh igcc run, then keep parsers alive between edits without a background service. [По-русски ↓](#по-русски)

This is an opt-in experiment for **Debian 13 amd64**, igcc 0.5.0 exp2 and trusted, local CMake/Ninja projects. A separate build directory makes comparisons and removal straightforward. Regular `ig++` works without this package. The optional build mode first appeared in lab2.

## First use

Download the amd64 `igcc` and `igcc-lab` Debian packages plus their checksum files from the [releases page](https://github.com/russkiylis/igcc/releases). In the directory containing the two packages, verify the actual filenames and install them. If exp2 is already installed, install the lab package alone.

```sh
sha256sum -c igcc_0.5.0.exp2_amd64.deb.sha256
sha256sum -c igcc-lab_0.5.1.lab2_amd64.deb.sha256
sudo apt install ./igcc_0.5.0.exp2_amd64.deb ./igcc-lab_0.5.1.lab2_amd64.deb
igcc-lab --version
igcc-lab demo --pairs 2
```

In your project, start with a new build directory. Keep any project-specific dependency and Qt settings. The commands below use the same flags for the checked and timed builds.

```sh
cmake -S . -B build-live -G Ninja \
  -DCMAKE_C_COMPILER=/usr/bin/igcc \
  -DCMAKE_CXX_COMPILER=/usr/bin/ig++ \
  -DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/igcc-lab-launch \
  -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON \
  -DCMAKE_UNITY_BUILD=OFF -DCMAKE_BUILD_TYPE=Release

igcc-lab build build-live -j2 --check --verbose --report checked.json
ctest --test-dir build-live --output-on-failure
```

`--check` runs an extra compile for each otherwise successful trial and checks the object, dependency bytes, exit status and diagnostics. It costs time. A mismatch discards the trial, asks the launcher to use the original compiler and marks this invocation unsuccessful. Run the project’s own tests as well. For a clean measurement after checking, clean the separate build directory or configure another equivalent directory.

```sh
cmake --build build-live --target clean --parallel 2
/usr/bin/time -p igcc-lab build build-live -j2 --report clean.json
igcc-lab build build-live -j2 --interactive --report edits.json
```

In interactive mode the first invocation builds the current tree. After that, edit and save a `.cpp`, then press **Enter** in the terminal. Press **r** and Enter to drop the parser state and rescan all groups. Press **q** and Enter or send EOF to finish and save the report. If you start from an up-to-date tree, the first actual compile must still pay for parser setup. To measure an entire session from scratch, clean before starting interactive mode.

For comparison, time `cmake --build build-live --parallel 2` after the same clean step. The launcher simply executes the configured compiler outside a session. A second ordinary build directory without the launcher excludes even its initial process startup. Keep source versions, build configuration, jobs and linker fixed. Test several clean builds in alternating order and use fresh edits. A no-op build measures scheduling overhead.

## Reading the output

| Field or switch | Meaning |
|---|---|
| `candidates` | Files in matching groups in the database, including possible QML files that will be generated later. |
| `served` | Trial objects accepted in this build, including the first file of a group. |
| `reused` | Accepted objects for which that parser slot was already initialized. |
| `verified` | Trial objects checked successfully against a fresh direct compile. |
| `direct` | Observed launcher requests sent to the original compiler. Some other commands bypass the launcher entirely. |
| `-j2` | At most two CMake jobs and two parser slots. Large Qt headers can hold hundreds of MiB per slot. |
| `--target app` | Build only a named target and its prerequisites. Repeat to select more targets. |
| `--minimum 3` | Consider groups of at least three similar files. Larger groups amortize startup better. |
| `--verbose` | Print counts by reason for a direct retry. |
| `--report path.json` | Write a new private file when the command finishes. Existing paths are never overwritten. Timings are nanoseconds. |

The report contains counts, command fingerprints, timing, memory and failure categories. Diagnostic length and a digest help group repeated failures. Raw diagnostics still appear through the original compiler. Reports exclude source paths, code, command lines, environment values and diagnostic text. Nothing is uploaded. Treat digests as local identifiers, especially for confidential projects.

## Coverage and limits

- The native launcher sends only an invocation digest over a private local socket. It includes the working directory, relevant environment and exact arguments. The controller accepts matching entries in the compilation database for `/usr/bin/ig++` or the installed igcc 16 driver. Always use a trusted source and build tree. Running a build executes the project’s own code.
- Candidates have matching flags and directories. They begin with the same quoted include, with matching private-header patterns, or with the restricted Qt 6 `qmlcachegen` banner and `<QtQml/qqmlprivate.h>`. Other commands continue through their configured compiler. This includes C, debug information, modules, PCH, LTO, response files, plugins and unsupported switches. The underlying compiler still decides the C++ dialect.
- A supported invocation can still be refused, including on diagnostics, time-dependent macros, a changed prefix or changed header searches. Use `--check` before trusting a new project or new flags. Reported timing includes setup for the run. The original compiler handles retries. A lost connection after dispatch fails the build to avoid concurrent writes to one object.
- Each compilation assumes stable inputs and toolchain for that invocation. Use a local Linux filesystem with reliable file identity, modification and change times. Do not edit an input while it is being compiled. Checks for newly present headers apply **when Ninja requests the object**. Ninja cannot always infer a new shadowing include from a past dependency file. Clean or explicitly rebuild affected targets after changing search paths or adding such files.
- The compilation plan is kept in memory and refreshed when the database metadata changes. The launcher still checks actual invocation and source identity. If a generated file or prefix becomes eligible later, press **r**. No persistent object cache is used by the experiment. Explicitly selected older compilers or conflicting environment modes stay on the ordinary path.
- This is an experimental subset. Timing on dense QML groups does not predict the whole project's result. [Qt Quick experiment](../experiments/qml/) · [Editing experiment](../experiments/watch/) · [Measurements of the installed launcher](RESULTS.md).

## IDEs, removal and rebuilding from source

Use a separate CMake profile in CLion, Qt Creator or VS Code. Add the compiler, launcher and database settings above to that profile. Use the IDE terminal for `igcc-lab build <directory>`. The ordinary Build button still works, and runs the configured compiler directly unless launched inside a live session. Avoid simultaneous builds of the same directory. The older `scan`, `bench` and `demo` commands are described in the [lab1 measurement guide](../lab/).

Before uninstalling, finish the session and remove the launcher from the CMake profile. Run `cmake -S . -B build-live -DCMAKE_CXX_COMPILER_LAUNCHER=` or discard this test build directory. Then `sudo apt remove igcc-lab` leaves the base compiler installed. No service, shell profile or system compiler selection is changed.

The matching source download includes the GCC source, patches, native launcher, profile inputs and a `rebuild` script. Use a clean Debian 13 amd64 environment with igcc exp2, the dependencies in `next/BUILD.md`, OpenSSL development headers (`libssl-dev`) and LLVM 19 with BOLT. In the extracted source tree run `sha256sum -c SHA256SUMS`, then `JOBS=2 bash rebuild` as a regular user. This is a source rebuild recipe. Different build paths and native linking can change binary hashes.

## По-русски

**Теперь можно собрать проект через `igcc-lab build` и сохранить разбор заголовков между правками.** Каждый файл по-прежнему компилируется отдельно. Эксперимент работает в Debian 13 на amd64 и требует точную версию igcc 0.5.0 exp2. Установка lab2 обновит прежний lab1. Обычная команда `ig++` остаётся доступной.

1. Скачай с [GitHub](https://github.com/russkiylis/igcc/releases) два пакета для amd64 с контрольными суммами. Проверь и установи их командами вверху. Если exp2 уже стоит, нужен только пакет lab2.
2. Настрой новую папку сборки через CMake и Ninja по примеру выше. Сохрани нужные твоему проекту пути Qt и остальные настройки. В CLion, Qt Creator и VS Code удобно завести отдельный профиль CMake.
3. Первый раз запусти `igcc-lab build build-live -j2 --check --verbose --report checked.json`. Этот режим тратит время на дополнительную компиляцию и сравнивает байты объектов, зависимости, код возврата и сообщения. При несовпадении вывод опытного компилятора отбрасывается. Сборку продолжает основной компилятор, а команда проверки вернёт ошибку. Прогони и тесты своей программы.
4. Для замера убери `--check`. Очисти тестовую сборку, оставь одинаковые флаги и число потоков. Для сравнения используй `cmake --build build-live --parallel 2` и `igcc-lab build build-live -j2`. Между ними каждый раз снова очищай каталог через цель `clean`. Повтори несколько раз, меняя порядок. Обычная кнопка сборки в IDE вызывает основной компилятор. Для ускоренного режима открой терминал.
5. Для работы над кодом запусти `igcc-lab build build-live -j2 --interactive --report edits.json`. Когда появится приглашение, сохрани правку и нажми **Enter**. Чтобы перечитать группы с нуля, введи **r**. Для завершения введи **q**. Фонового сервиса нет. Пока сессия открыта, каждый процесс может удерживать сотни мегабайт. Не запускай вторую сборку в той же папке.

В строке результата `candidates` показывает потенциальных участников групп, `served` — принятые объекты, `reused` — сколько раз пригодился уже запущенный разбор, `verified` — сколько результатов совпало при проверке. `direct` учитывает запросы, которые запускатель передал исходному компилятору. Другие команды могут обойти его целиком. Если изменился один файл, а в памяти ещё ничего нет, ускорения может не быть.

Опция `--target имя` выбирает отдельную цель. По умолчанию `--minimum 3` ищет группы от трёх файлов. Ключ `--report` создаёт новый локальный JSON с временем в наносекундах, счётчиками, причинами отказа и контрольными суммами. Файл с таким именем уже существует — выбери другое. В отчёт не попадают исходники, пути, флаги и текст ошибок. Настоящие сообщения компилятора останутся в терминале. Никаких автоматических отправок нет.

Режим рассчитан на доверенные проекты, обычную локальную файловую систему Linux и стабильные входные файлы в течение одного вызова компилятора. Вызовы с отладочной информацией, PCH, LTO, неподдерживаемыми ключами или другой версией GCC выполняются обычным путём. Не меняй код во время компиляции. Учитывай, что новый заголовок в более приоритетной папке сам по себе может не заставить Ninja пересобрать объект. После таких изменений лучше сделать чистую сборку.

Чтобы убрать эксперимент, выйди из сессии и очисти поле запуска в профиле. Можно выполнить `cmake -S . -B build-live -DCMAKE_CXX_COMPILER_LAUNCHER=` или удалить отдельную тестовую сборку. Затем `sudo apt remove igcc-lab` удалит пакет эксперимента. Системный GCC и установленный igcc останутся на месте.
