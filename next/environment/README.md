# igcc-env

**Run your existing build with one GCC 16.2 toolchain.** Put `igcc-env` before CMake, Make or a build script. The same command can run `gcc`, `g++`, `gcc-ar` and `gcov` without editing your project or replacing the Debian tools. Your next plain command keeps its usual settings. [По-русски](#по-русски)

## Try it

Install [igcc 0.5.0 exp2](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2) for your CPU first. Download the [optional igcc-env package and checksum](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-env1) to the same folder. From that folder run

~~~sh
deb=igcc-env_0.5.0.exp2.env1_all.deb
sha256sum -c "$deb.sha256" && sudo apt install "./$deb"
igcc-env --check
~~~

For a trial without installing the companion, run `sh next/environment/igcc-env --check` from this checkout. It uses the existing igcc package.

From the project root, choose a **fresh build folder**. CMake caches the absolute compiler paths on first configure.

~~~sh
igcc-env cmake -S . -B build-igcc -G Ninja
igcc-env cmake --build build-igcc -j2
igcc-env --runtime ctest --test-dir build-igcc --output-on-failure
~~~

Use `igcc-env make -j2` for a Makefile. For a whole script try `igcc-env sh ./build.sh`. If a program needs the private C++ runtime, run `igcc-env --runtime ./build-igcc/app`. The default keeps your library search path. To remove only this command run `sudo apt remove igcc-env`.

## What changes

| Within the command | Selection |
|---|---|
| `CC`, `CXX` | `/usr/lib/igcc/bin/gcc` and `g++`, aliases for igcc and ig++ |
| `gcc`, `g++`, `cc`, `c++` on PATH | The same native drivers using the bundled `cc1` and `cc1plus` |
| `CPP`, `AR`, `NM`, `RANLIB` | Bundled `cpp`, `gcc-ar`, `gcc-nm` and `gcc-ranlib` |
| `GCOV`, `GCOV_TOOL`, `GCOV_DUMP`, `LTO_DUMP` | Tools under `/usr/lib/igcc/toolchains/16/bin` |
| `--runtime` | Calls `igcc-run` to set `LD_LIBRARY_PATH` for this command and its children |

The archive wrappers supply the matching GCC LTO plugin to binutils. Ordinary `ar`, `nm`, `ranlib`, the assembler and linker still come from the host. In particular, an archive wrapper can report the binutils version. Build systems decide which variables they honour. A preset, an absolute path such as `/usr/bin/g++`, a versioned tool name, `-B` or a compiler launcher can override the choice. Unset `IGCC_DISABLE=1` and any `IGCC_GCC` other than `16` first. Keep the [lab session](../debug/) in its own build directory.

`--check` reports what this environment will find. After configuring, inspect what CMake chose in the actual directory.

~~~sh
grep -E '^CMAKE_(C|CXX)_COMPILER(_AR|_RANLIB)?:' build-igcc/CMakeCache.txt
igcc-env g++ -print-prog-name=cc1plus
~~~

[Debian 13 amd64 run](results/debian-amd64.txt) · [Integration test](smoke) · [First build and IDE setup](../../docs/QUICKSTART.md). Both exp2 archives contain the required paths. Only amd64 was run for this preview. This companion selects existing tools. It adds no new compiler optimizations.

## Rebuild and test

From the repository root on Debian, with `igcc`, CMake, Ninja, Make, dpkg-dev and Python 3 installed, use a new output directory. The small companion includes its entire source and packaging recipe in `/usr/share/doc/igcc-env/source`. The test extracts its own copy of the package in a temporary directory and rebuilds it from that source.

~~~sh
python3 -B next/environment/test_environment.py
sh next/environment/package out-env
deb=out-env/igcc-env_0.5.0.exp2.env1_all.deb
python3 -B next/environment/verify_package.py "$deb"
bash next/environment/smoke "$deb"
~~~

## По-русски

**Одной командой выбери комплект GCC 16.2 для конкретной сборки.** Например, `igcc-env make -j2` подойдёт для Makefile с обычными командами `gcc` и `g++`. Для скрипта можно написать `igcc-env sh ./build.sh`. После выхода из команды в терминале остаётся твоё обычное окружение.

Сначала установи [igcc 0.5.0 exp2](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2) для своего процессора. Затем скачай [дополнение и файл контрольной суммы](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-env1). В папке загрузки выполни

~~~sh
deb=igcc-env_0.5.0.exp2.env1_all.deb
sha256sum -c "$deb.sha256" && sudo apt install "./$deb"
igcc-env --check
~~~

Для пробы можно запустить `sh next/environment/igcc-env --check` из этого репозитория. Тогда достаточно установленного базового пакета igcc.

В корне проекта выбери **новую папку сборки**. CMake запоминает пути при первой настройке.

~~~sh
igcc-env cmake -S . -B build-igcc -G Ninja
igcc-env cmake --build build-igcc -j2
igcc-env --runtime ctest --test-dir build-igcc --output-on-failure
~~~

`CC` и `CXX` указывают на `gcc` и `g++` из `/usr/lib/igcc/bin`. Они запускают те же компиляторы, что `igcc` и `ig++`. Для `cc` и `c++` это тоже работает. Из `/usr/lib/igcc/toolchains/16/bin` берутся препроцессор `cpp`, утилиты для архивов `gcc-ar`, `gcc-nm`, `gcc-ranlib`, инструменты покрытия `gcov`, `gcov-tool`, `gcov-dump` и просмотра LTO `lto-dump`.

Утилиты для архивов вызывают системные программы с подходящим плагином GCC для LTO. Поэтому `gcc-ar --version` может напечатать версию binutils. Обычные `ar`, `nm`, `ranlib`, ассемблер и линковщик остаются системными. Параметр `--runtime` подключает библиотеки igcc только на время запуска. Например, `igcc-env --runtime ./build-igcc/app`.

Если в скрипте явно задан `/usr/bin/g++`, указан номер версии, ключ `-B` или компилятор выбран в пресете, проверь фактические пути. Сборка может игнорировать переменные окружения. Убери `IGCC_DISABLE=1` и выбор другой версии через `IGCC_GCC`. Для [igcc-lab](../debug/#по-русски) оставь отдельную папку.

~~~sh
grep -E '^CMAKE_(C|CXX)_COMPILER(_AR|_RANLIB)?:' build-igcc/CMakeCache.txt
igcc-env g++ -print-prog-name=cc1plus
~~~

Вот [результат проверки на Debian 13 amd64](results/debian-amd64.txt). Файлы на месте в обоих пакетах exp2. На ARM64 проверили состав архива, саму сборку через `igcc-env` пока запускали только на amd64. Дополнение выбирает существующие инструменты. Оно само по себе не ускоряет компиляцию.

Для самостоятельной сборки выполни [четыре команды выше](#rebuild-and-test) в корне репозитория. Все исходники дополнения вместе со сценарием сборки входят в пакет. Удалить его отдельно можно командой `sudo apt remove igcc-env`.
