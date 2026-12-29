# Rebuilding a private static library

**Updating Qt Creator's sdktool after 16 C++ edits took 10.17 s with LLVM thin archives and 13.32 s with ordinary GNU archives.** Most of the gain was available with ordinary LLVM tools alone, at 10.59 s. The last 0.42 s required keeping the objects next to the build. The compiler was identical throughout. [По-русски](#по-русски) · [Timing data](results/)

![Time spent on 16 builds and updating archives](edits-en.svg)

| Tools on Debian 13 | Clean (s) | 16 edits (s) | Archive step (s) | Final link (s) |
|---|---:|---:|---:|---:|
| GNU 2.44 | 11.598 | 13.319 | 3.742 | 0.891 |
| GNU 2.44 thin | 11.484 | 11.380 | 1.806 | 0.890 |
| LLVM 19 | 11.432 | 10.590 | 1.026 | 0.884 |
| LLVM 19 thin | 11.404 | 10.166 | 0.593 | 0.892 |

Each column is a median of four sessions. The last two cover steps **inside** the edit series. A separate one-round screen is excluded. Changing the archive format alone reduced the time for 16 edits by 14.44–14.62% with GNU and 3.91–4.10% with LLVM across the four comparisons. The payload of an ordinary archive is self-contained. Here a thin archive held paths and symbol information and went from 31,994,368 to 765,100 bytes for the initial state. The referenced objects still occupy space.

### Try it

1. Start with [the ordinary LLVM settings](../../../docs/QUICKSTART.md#repack-static-libraries-faster) in a separate build directory.
2. For an **internal, build-tree-only** static library, save [igcc-thin.cmake](igcc-thin.cmake) next to that target's CMakeLists.txt. Add the following after its `add_library`, replacing `MyInternalLib` with its actual target name.

~~~cmake
include("${CMAKE_CURRENT_SOURCE_DIR}/igcc-thin.cmake")
igcc_local_thin_archive(MyInternalLib)
~~~

3. Check the actual command with `ninja -C build -t commands`. The archive step should pass `--thin`. Run your tests. To undo this, remove the two lines and regenerate the build in a fresh directory.

Keep ordinary archives if you distribute, install or copy the library, delete the objects early or send the archive alone to another machine. We tested Linux, Ninja and ordinary ELF objects. The helper does not check your install rules, deployment scripts, cache uploads, archiver versions or LTO support. Nothing is enabled automatically by igcc.

### What was compared

Each run starts from a fresh build tree with 25 objects. One of 23 library members changes at a time, then Ninja recreates the archive, updates the index and relinks. The [same 16 edits](../../launch/edits.py) touch four source files. Four rotations balance the position and previous tool. On a shared Ryzen 5 3600 we used Qt 6.8.2, CMake, Ninja `-j2`, mold and [lab4](../../debug/) with `edit --overlap`, `-O0 -g`, no PCH, unity builds or object cache. CMake setup, writing edits, validation and closing the session are outside the timer. Each new executable was checked before the next edit.

For all 17 states per session the harness checks objects, dependencies, member order and contents, linked executables and help output. It reads each archive with GNU ar, including those written by LLVM. In this run the ordinary archives matched byte for byte between GNU and LLVM. A thin directory can stay the same when object contents change, so we read all 23 referenced members again. The [small test](probe) also covers two equal object basenames in different directories, rebuilding a missing object and linking with bfd or mold.

### Reproduce

Offline verification from this repository needs Python 3.11 or newer. The optional CMake target test uses CMake, Ninja and a C++ compiler.

~~~sh
cd next/experiments/thin
python3 -B test_thin.py
python3 -B verify_thin.py
python3 -B chart.py
~~~

For a fresh comparison in the amd64 research environment, use the [same Qt Creator archive](../archives/) and [lab4](../../debug/). The LLVM 19 tools must be installed alongside GNU binutils.

~~~sh
bash probe
python3 -B time_thin.py "$CREATOR" screen.json.gz --mode screen --profile debug
python3 -B time_thin.py "$CREATOR" four.json.gz --mode balanced --profile debug
~~~

## По-русски

**В Debug на 16 правок с линковкой ушло 13,32 с с обычным GNU ar, 10,59 с с обычным LLVM ar и 10,17 с с LLVM ar в режиме `--thin`.** Для большинства пользователей сначала стоит попробовать [обычные инструменты LLVM](../../../docs/QUICKSTART.md#как-ускорить-пересборку-статических-библиотек). Дополнительная экономия в 0,42 с потребовала оставить объектные файлы на месте.

![Время пересборок и упаковки библиотек](edits-ru.svg)

Обычная статическая библиотека содержит копии объектных файлов. В режиме `--thin` в неё попадают ссылки на эти файлы и индекс символов. В первой сборке размер самого архива сократился с 31 994 368 до 765 100 байт. Объектные файлы продолжают занимать место. Если библиотеку нужно установить, скопировать, отправить в кеш отдельно или перенести на другую машину, оставь обычный формат. Режим с LTO здесь не проверяли.

### Как попробовать

Для **внутренней статической библиотеки**, которая всегда остаётся в каталоге сборки, сохрани [igcc-thin.cmake](igcc-thin.cmake) рядом с её CMakeLists.txt. Сразу после `add_library` добавь две строки и подставь имя цели вместо `MyInternalLib`.

~~~cmake
include("${CMAKE_CURRENT_SOURCE_DIR}/igcc-thin.cmake")
igcc_local_thin_archive(MyInternalLib)
~~~

Настрой новую папку сборки с Ninja под Linux. В выводе `ninja -C build -t commands` проверь, что команда создания библиотеки содержит `--thin`. Запусти тесты. Для отката убери две строки и пересоздай каталог сборки. Скрипт проверяет тип цели, но не знает, как её распространяют. По умолчанию igcc эти настройки не меняет.

### Что проверили

На одной машине Ryzen 5 3600 сравнили четыре варианта упаковки с одним и тем же компилятором. На каждый пришлось четыре сеанса, порядок чередовали. Пробную серию в медианы не включали. Использовали Qt 6.8.2, Ninja `-j2`, mold и [lab4](../../debug/#по-русски) с `edit --overlap` и `-O0 -g`. Отключили PCH, объединение файлов и кеш объектов. Время настройки CMake, внесения изменений, проверок и выхода из сеанса исключили.

Каждый раз собирали sdktool с нуля, затем правили четыре файла по четыре раза. При каждой правке менялся один из 23 объектов библиотеки, приложение заново линковалось. По отдельным сериям переход с обычного архива на `--thin` сократил время правок на 14,44–14,62% у GNU и на 3,91–4,10% у LLVM. Время линковки почти не изменилось.

Сверили все 17 состояний программы в каждом сеансе. Совпали объектные файлы, зависимости, порядок и содержимое элементов архива, исполняемые файлы и вывод справки. Обычные архивы GNU и LLVM совпали даже побайтно. У тонкого архива содержимое может не меняться при изменении объектов. Поэтому каждый раз читали данные по всем ссылкам. Отдельно [проверили](probe) bfd и mold, одинаковые имена файлов в разных папках и восстановление отсутствующего объекта через Ninja.
