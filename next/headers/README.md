# igcc-lab 0.5.1 lab5

**Reuse C++ headers guarded by `#ifndef`, keep the parser of one frequently edited file and build QML components in nested directories.** The two C++ options are independent and opt-in. No background service is installed. [По-русски](#по-русски)

Experimental Debian 13 amd64 companion to **igcc 0.5.0 exp2**. This replaces an older version of igcc-lab. Close previous sessions before upgrading. For a trusted local project, keep your ordinary build and use a separate directory. The portable shell companion `igcc-env` is optional and not required here.

### First run

Download the amd64 packages and matching `.sha256` files from [exp2](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2) and [lab5](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab5). Run the following in the download directory. If exp2 is already installed, omit its file.

~~~sh
sha256sum -c igcc_0.5.0.exp2_amd64.deb.sha256 &&
  sha256sum -c igcc-lab_0.5.1.lab5_amd64.deb.sha256 &&
  sudo apt install ./igcc_0.5.0.exp2_amd64.deb ./igcc-lab_0.5.1.lab5_amd64.deb
igcc-lab --version
igcc-lab demo --pairs 2
~~~

Run the following from the project directory. Add your usual Qt settings if needed. Use `-j1` on a small machine. `-j2` permits two build jobs. With `--keep` there can be one extra idle parser beyond the ordinary pool.

~~~sh
cmake -S . -B build-lab5 -G Ninja \
  -DCMAKE_C_COMPILER=/usr/bin/igcc \
  -DCMAKE_CXX_COMPILER=/usr/bin/ig++ \
  -DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/igcc-lab-launch \
  -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON \
  -DCMAKE_UNITY_BUILD=OFF -DCMAKE_BUILD_TYPE=Debug
igcc-lab-plan build-lab5 --guards
igcc-lab edit build-lab5 -j2 --guards --overlap --check --verbose --report compare.json
~~~

`igcc-lab-plan` estimates how many commands can share work, without running the compiler. Use it twice, with and without `--guards`. Add `--keep src/main.cpp` to check one candidate, `--json` for counts or `--assume-igxx` to preview an existing GCC project without changing its settings. Counts are provisional. No source text, flags or project paths appear in the report.

In `igcc-lab edit`, wait for the prompt. Save an edit to a function and press **Enter**. Use **r** and Enter to discard the state and scan again after configuration or tool changes. Use **q** and Enter to exit. Run `igcc-run ctest --test-dir build-lab5 --output-on-failure`.

* `--check` verifies reused work by compiling the input again. Start with it. For timings use a different empty build directory and omit `--check`. Retain the results and run your tests.
* `--guards` tries sharing across matching sibling `.h` or `_p.h` headers that start with a simple `#ifndef` and a matching empty `#define`. The compiler checks guard use, include paths and the prefix before switching. It can decline and compile normally. A short printable copyright notice may differ.
* `--keep path/to/main.cpp` retains one eligible **individual** file starting with its first compilation in this session. Use a real path relative to your current directory. A file already handled by a shared group does not need an individual slot. There is one extra idle compiler process and its memory cost depends on the includes. There is no benefit when the selected file never compiles.
* `--overlap` permits early assembly when a worker is free. Nested QML paths below `.rcc/qmlcache` are recognized automatically if their options qualify.
* `--report FILE` writes a local JSON record. Use another name per session. Exit codes, diagnostic byte counts, hashes and fallback reasons help separate compiler errors from reuse refusals. Save the original terminal output for the actual messages. Review reports before sharing. Nothing is sent automatically.

Review the saved steps with `igcc-lab-report compare.json --details`. Use `--json` instead of `--details` to export counts, reasons and timings without event IDs. "Accepted" includes a first compilation that prepares a parser. "Reused" counts only subsequent uses. Time spent waiting for your next command is excluded. Monitor failures and verify your program separately.

Keep source files and dependencies unchanged while a step is running. Do not share a build directory between active sessions. An unverified result may differ from ordinary GCC. A working build does not guarantee equivalent behaviour on another project. No experimental late GIMPLE rewriting is included. Removing `igcc-lab` leaves igcc and system GCC intact. Reconfigure without `CMAKE_CXX_COMPILER_LAUNCHER` or return to the previous build directory first.

### Use one target or rebuild the compiler

Add `--target your_target` to test one executable and its dependencies. For the experiment, run `igcc-lab edit` in a terminal. An ordinary IDE or Ninja build outside the session calls the configured compiler directly. Just installing this package does not activate sharing. Close the session before an external build.

The source archive includes the GCC release, igcc changes, profiling data and a `rebuild` script. In a fresh extracted tree with the [build prerequisites](https://github.com/russkiylis/igcc/blob/v0.5.1-lab5/next/BUILD.md) and exp2, run `JOBS=2 bash ./rebuild` as a regular user. The resulting package is under `build/dist`. The GCC checksum embeds absolute build paths. See [the separate filesystem recipe](https://github.com/russkiylis/igcc/tree/v0.5.1-lab5/next/headers#repeat-the-build) to compare the binary with the release using the same internal paths.

<a id="repeat-the-build"></a>
For this comparison, use the repository at tag `v0.5.1-lab5`, a disposable merged-/usr Debian 13 root with the same tools and exp2, Bubblewrap and Python 3.11 or newer on amd64. Run `bash next/headers/isolate ROOT SOURCE.tar.xz NEW_OUTPUT`. The script checks the release digest, mounts tools read-only, builds offline from an empty tree, then verifies the package hash from the archive. Do not pass the host root or an existing output directory.

## По-русски

**Теперь можно повторно использовать разбор заголовков с `#ifndef` и заранее сохранить разбор одного часто меняющегося файла.** Для QML распознаются и вложенные каталоги. Это экспериментальное дополнение к igcc 0.5.0 exp2 для Debian 13 amd64. При установке оно заменит предыдущий igcc-lab. Перед обновлением закрой старые сеансы.

Скачай пакеты для amd64 и файлы контрольных сумм из [exp2](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2) и [lab5](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab5). Выполни первый блок команд выше из папки загрузок. Если exp2 уже стоит, пропусти его проверку и убери его имя из команды установки. Второй блок выполняй из корня своего проекта в новой папке сборки. При необходимости добавь свои пути к Qt.

Перед сборкой запусти `igcc-lab-plan build-lab5 --lang ru`, потом повтори с `--guards`. Команда читает базу и начало локальных файлов. Она покажет, где возможно повторное использование и почему часть команд не подошла. Флаг `--keep src/main.cpp` проверяет конкретный файл. С `--assume-igxx` можно оценить уже настроенный проект на GCC без изменения настроек. `--json` выводит числа и категории без путей, исходников и флагов. По числу кандидатов нельзя предсказать выигрыш в секундах.

Для первой проверки оставь `--check`. Компилятор повторит ускоренные операции обычным способом и сравнит результат. Дождись приглашения, сохрани правку внутри функции и нажми **Enter**. Команда **r** с Enter сбрасывает состояние и перечитывает настройки. Команда **q** с Enter завершает сеанс. Для тестов выполни `igcc-run ctest --test-dir build-lab5 --output-on-failure`.

Для отдельного замера без повторной проверки возьми новую папку сборки. Пример с выбранным файлом, если он есть в твоём проекте и участвует в сборке, выглядит так

~~~sh
igcc-lab edit build-lab5 -j2 --guards --keep src/main.cpp --overlap --report timing.json
~~~

* `--guards` включает повторное использование соседних `.h` и `_p.h` с простыми `#ifndef` и пустым `#define`. Начальные комментарии с копирайтом могут отличаться. Компилятор проверяет заголовки и использование макроса. Если общий разбор не подходит, запускается обычная компиляция.
* `--keep` оставляет дополнительный процесс для одного файла с индивидуальным набором заголовков. Укажи путь от текущего каталога. Если файл входит в общую группу, отдельный процесс для него не нужен. Потребление памяти зависит от заголовков.
* `--overlap` позволяет начать ассемблирование раньше при наличии свободного потока.
* `--report` сохраняет локальный JSON. В нём есть коды возврата, размеры и хеши диагностик и причины отказа от повторного использования. Сохрани и сам вывод терминала. Перед отправкой проверь содержимое. Автоматической отправки нет.

Чтобы проверить одну цель с зависимостями, добавь `--target имя_цели`. Вне сеанса сборка из IDE или Ninja просто вызывает выбранный компилятор. После установки для ускорения нужно запустить `igcc-lab edit` в терминале. Перед внешней сборкой выйди из сеанса.

Команда `igcc-lab-report compare.json --lang ru --details` покажет время и результат каждого шага. Для машинной обработки замени `--details` на `--json`. В графу «принято» попадает и первая компиляция, при которой создаётся состояние. В графу «повторно» входят только дальнейшие использования. Время, пока ты редактируешь код между сборками, не учитывается.

Работай только с доверенными проектами. Между правками дождись завершения шага. Не запускай два сеанса в одном каталоге. Без `--check` возможны отличия от обычной сборки, поэтому запускай тесты проекта. Эксперименты с точечной заменой промежуточного кода в пакет не входят. Для отката вернись к обычной папке сборки или убери `CMAKE_CXX_COMPILER_LAUNCHER`. После этого можно удалить дополнение командой `sudo apt remove igcc-lab`.

### Как пересобрать сам компилятор

В архиве исходников есть GCC, наши изменения, профили и сценарий сборки. Подготовь [инструменты](https://github.com/russkiylis/igcc/blob/v0.5.1-lab5/next/BUILD.md) и exp2. В свежераспакованной папке от обычного пользователя запусти `JOBS=2 bash ./rebuild`. Пакет появится в `build/dist`. Абсолютные пути попадают в контрольную сумму GCC и могут изменить результат.

Для побайтной проверки по тем же внутренним путям возьми репозиторий на теге `v0.5.1-lab5`. Нужны отдельная корневая папка Debian 13 amd64 с объединённым /usr, теми же инструментами и exp2, Bubblewrap и Python 3.11 или новее. Из репозитория запусти `bash next/headers/isolate ROOT SOURCE.tar.xz NEW_OUTPUT`. Укажи отдельную систему, архив исходников и ещё не существующую папку результата. Сценарий проверит архив, подключит инструменты только для чтения, соберёт пакет без сети и сверит его хеш.
