# igcc · Faster GCC builds on Debian

**Save time on C and C++ builds while keeping the GNU toolchain.** In our first full Qt 6.8.2 comparison, igcc saved **4 min 31 s** on 8,691 compilations. Same Ryzen, same mold linker, no precompiled headers, unity builds or object cache.

[**First build, IDE setup and timing guide →**](docs/QUICKSTART.md) · [CLion](docs/QUICKSTART.md#clion) · [Qt Creator](docs/QUICKSTART.md#qt-creator) · [VS Code](docs/QUICKSTART.md#vs-code)

[**Download v0.4.0**](https://github.com/russkiylis/igcc/releases/tag/v0.4.0) · [Install](#install) · [Measurements](#measurements) · [How it works](#how-it-works) · [**По-русски ↓**](#по-русски)

- **Keep your build files.** Set `CC=igcc CXX=ig++`. CMake detects GNU 14.2. The Debian drivers, system headers, libstdc++ and your target flags stay in use.
- **Try it alongside GCC.** Two commands and a separate build directory are enough. No changes to `/usr/bin/gcc`, `g++`, `cc`, `c++` or `ld`.
- **Use the same amd64 package on different CPUs.** The lexer selects SSE2 or AVX2 at runtime. There is a separate native package for ARM64.
- **Measure your own project.** The optional [igcc-pilot](pilot/README.md) compares clean builds and real edits. [igcc-log](feedback/README.md) records failures locally, with no automatic uploads.

[![Qt clean build, 36 min 47 s with GCC and 32 min 16 s with igcc](docs/art/qt-build.svg)](releases/0.4.0/github/README.md)

## Install

**Pilot release for Debian 13.** Requires `gcc-14` and `g++-14` **14.2.0-19**. Check `apt-cache policy gcc-14 g++-14` first. If your system needs a newer GCC package, keep it and build a matching version of igcc. The development branch is experimental.

| Architecture | Debian package | Matching GCC + igcc sources |
|---|---|---|
| Intel / AMD x86-64 | [amd64.deb](https://github.com/russkiylis/igcc/releases/download/v0.4.0/igcc_0.4.0_amd64.deb) | [amd64 source](https://github.com/russkiylis/igcc/releases/download/v0.4.0/igcc_0.4.0_amd64_source.tar.gz) |
| 64-bit ARM | [arm64.deb](https://github.com/russkiylis/igcc/releases/download/v0.4.0/igcc_0.4.0_arm64.deb) | [arm64 source](https://github.com/russkiylis/igcc/releases/download/v0.4.0/igcc_0.4.0_source.tar.gz) |

~~~sh
(
  set -eu
  base=https://github.com/russkiylis/igcc/releases/download/v0.4.0
  deb="igcc_0.4.0_$(dpkg --print-architecture).deb"
  curl -fLO "$base/$deb"
  curl -fLO "$base/$deb.sha256"
  sha256sum -c "$deb.sha256"
  sudo apt install "./$deb"
)
~~~

In the root of a CMake project, use a fresh build directory. Keep your usual build type and job count.

~~~sh
CC=igcc CXX=ig++ cmake -S . -B build-igcc -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build-igcc -j4
ctest --test-dir build-igcc --output-on-failure
~~~

`ig++ -print-prog-name=cc1plus` should point to `/usr/libexec/igcc/14/cc1plus`. Check the installed package with `dpkg-query -W igcc`. To roll back, switch to your previous GCC build directory. Remove the package with `sudo apt remove igcc`.

## Measurements

[**Four fresh Qt edits on three machines**](bench/edit/three/) · [Time bars](bench/edit/three/fresh.svg) · [Debug, Release and RelWithDebInfo](bench/edit/three/configs.svg)

[**45 builds on three machines**](releases/0.4.0/fleet/) · [Five-project totals](releases/0.4.0/fleet/totals.svg) · [Qt with Clang](releases/0.4.0/github/qt.svg) · [Reproduce on Debian](bench/fleet/)

On **oneTBB, Protobuf, OpenSSL, FFmpeg and OpenCV**, igcc had the lowest build time in all ten x86 comparisons. Clang led on ARM64 for OpenSSL and FFmpeg and finished the five projects 6.1 s ahead of igcc. Each combination ran once. [Flags and runtime checks](bench/fleet/README.md)

These are **elapsed build times**. They do not measure the execution speed of the compiled program. All rows below use mold on both sides, without PCH, unity or ccache. Lower is better.

| Workload | GCC 14.2 | igcc 0.4.0 | Time saved |
|---|---:|---:|---:|
| [Qt 6.8.2 · first clean pair](releases/0.4.0/github/) · 8,691 jobs | 36m 47.02s | 32m 15.53s | **12.3%** |
| [Qt · C++ + QML + header edits](releases/0.4.0/github/real-edits.json) | 8.006 s | 7.469 s | **6.7%** |
| [Qt 6.8.2 · ARM64 VM](releases/0.4.0/github/README.md#qt-на-arm64) · 8,648 compilations | 1h 49m 10s | 1h 17m 25s | **29.1%** |
| [Qt Core only · Core i3 M 380](releases/0.4.0/github/x86/qt.svg) · 358 compilations | 485.78 s | 430.65 s | **11.3%** |
| [Template-heavy Qt · 65 units](releases/0.4.0/) · Ryzen 5 3600 | 38.24 s | 30.36 s | **20.6%** |
| [Qt · 17 units](releases/0.4.0/intel/qt-direct040.json) · Core i3 M 380 | 91.93 s | 77.16 s | **16.1%** |
| [Qt · 17 units](releases/0.4.0/arm64/qt-direct040.json) · ARM64 VM | 35.76 s | 31.50 s | **11.9%** |

The first two rows cover seven Qt modules, tests and examples on the Ryzen with Ninja `-j10`. The 8,691 jobs include 4,184 generated inputs. The edit row sums the medians of three distinct edits over four alternating rounds. A [second series with all six compiler orders](releases/0.4.0/github/real-three-edits.json) took 7.995 s with GCC, 7.412 s with igcc and 12.444 s with Clang. Qt selected different Debug optimization flags for Clang. All three passed the same 24 selected CTest tests. [Method and raw records](releases/0.4.0/github/) · [Reproduce the runs](bench/github/)

The full ARM64 build and Core-only laptop build each cover a single pair at `-j4`. The ARM VM ran GCC first. Host load and file caches can affect that gap. Compare compilers within a row. [Time with and without compiler jobs](releases/0.4.0/github/occupancy.svg) · [Choosing a smaller Ninja target](releases/0.4.0/github/qt-targets.svg)

**Where it loses.** On [9,000 tiny files](releases/0.4.0/scale/), filling the default cache took 30.36 s versus 22.79 s with bare GCC and 30.62 s with GCC + ccache. Restoring all 9,000 objects took 6.30 s versus 5.82 s with GCC + ccache. A new edit, a cache hit and an idle Ninja run are different measurements.

## How it works

igcc ships its own patched GCC `cc1` and `cc1plus`. We build those executables with Clang 19 and profile-guided optimization, ThinLTO and BOLT. Changes include [less repeated C++ lookup work](review/scopes/), [lexer scanning](review/simd/REVIEW.md) and [garbage collection limits](review/gc/LIMITS.md). Clang is also a separate benchmark competitor.

| Control | What it does |
|---|---|
| `IGCC_TRACE=1` | Print frontend, cache, pipe and linker choices to stderr |
| `IGCC_CACHE=0` | Bypass the internal ccache integration |
| `IGCC_LD=system` | Keep the system linker choice. An explicit `-fuse-ld=` has priority |
| `IGCC_DISABLE=1` | Run the stock GCC 14 driver without igcc changes |

**Known limits.** OpenMP, OpenACC, plugins, custom specs and response files take the system path. Heavy Debug compiles can use more memory. A Ryzen test reached 702 MiB per process versus 595 MiB. Pilot crash backtraces may omit function names. We isolated [one three-byte code generation difference](review/qt-codegen/hb-blob.md) in bundled HarfBuzz. The experimental fix is separate from v0.4.0.

**In the lab · amd64.** The latest [experimental build](review/options/) took **18.83% less time** than Debian GCC 14.2 to compile eight Qt 6 files (23.25 → 18.87 s), and 3.08% less than igcc 0.4.0 in a separate comparison. On a small Qt 5 Debug project it took 9.87 s vs 13.06 s for a clean build and 2.49 s vs 3.37 s for a one-file edit. No PCH or cache hits. [Three-compiler chart](review/options/visibility/qt.svg) · [Compatibility checks](review/options/visibility/dejagnu/).

[Build on amd64](docs/AMD64-BUILD.md) · [Build on ARM64](docs/BUILD.md) · [GCC source review](review/STATUS.md) · [Roadmap](ROADMAP.md) · [Contribute](CONTRIBUTING.md) · [GPL-3.0-or-later and third-party notices](NOTICE.md)

---

## По-русски

**igcc ускоряет сборку C и C++ на Debian, сохраняя привычный GCC.** В первой полной паре на Qt 6.8.2 он сэкономил **4 минуты 31 секунду** на 8 691 компиляции. На обеих сторонах одинаковый mold. Предкомпилированные заголовки, объединение файлов и кэш объектов отключены.

[**Первая сборка, настройка IDE и замеры →**](docs/QUICKSTART.md#по-русски) · [CLion](docs/QUICKSTART.md#настройка-clion) · [Qt Creator](docs/QUICKSTART.md#настройка-qt-creator) · [VS Code](docs/QUICKSTART.md#настройка-vs-code)

[**Скачать 0.4.0**](https://github.com/russkiylis/igcc/releases/tag/v0.4.0) · [Техническая справка](GUIDE.ru.md) · [Сравнить на своём проекте](pilot/README.md) · [Открыть замеры](releases/0.4.0/github/)

- **Сохраняешь проект и флаги.** Достаточно указать `CC=igcc CXX=ig++`. CMake видит GNU 14.2, используются штатные заголовки и libstdc++.
- **Ставишь рядом с GCC.** Системные компиляторы и линковщик остаются на месте. Для отката достаточно вернуться в прежний каталог сборки.
- **Один пакет для старых и новых x86-64.** Лексер сам выбирает SSE2 или AVX2. Для ARM64 есть отдельный нативный пакет. Архитектуру твоей программы по-прежнему задают флаги.
- **Проверяешь выигрыш и ошибки у себя.** [igcc-pilot](pilot/README.md) сопоставляет чистые сборки и реальные правки. [igcc-log](feedback/README.md) по желанию пишет локальный журнал без автоматической отправки.

### Установка

Пилот рассчитан на **Debian 13** с `gcc-14` и `g++-14` версии **14.2.0-19**. Проверь версии через `apt-cache policy gcc-14 g++-14`. Если система требует более новый GCC, сохрани его и собери подходящую версию igcc. В `main` идут эксперименты.

[Пакет amd64](https://github.com/russkiylis/igcc/releases/download/v0.4.0/igcc_0.4.0_amd64.deb) · [Пакет arm64](https://github.com/russkiylis/igcc/releases/download/v0.4.0/igcc_0.4.0_arm64.deb) · [Контрольные суммы](https://github.com/russkiylis/igcc/releases/download/v0.4.0/SHA256SUMS)

~~~sh
(
  set -eu
  base=https://github.com/russkiylis/igcc/releases/download/v0.4.0
  deb="igcc_0.4.0_$(dpkg --print-architecture).deb"
  curl -fLO "$base/$deb"
  curl -fLO "$base/$deb.sha256"
  sha256sum -c "$deb.sha256"
  sudo apt install "./$deb"
)
~~~

Из корня проекта CMake создай новый каталог сборки. Оставь привычный тип сборки и число потоков.

~~~sh
CC=igcc CXX=ig++ cmake -S . -B build-igcc -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build-igcc -j4
ctest --test-dir build-igcc --output-on-failure
~~~

Проверь `ig++ -print-prog-name=cc1plus`. Ожидаемый путь — `/usr/libexec/igcc/14/cc1plus`. Версию пакета покажет `dpkg-query -W igcc`. Удалить его можно командой `sudo apt remove igcc`. В [подробном руководстве](GUIDE.ru.md) есть примеры для qmake, Autoconf и Make.

### Сколько времени экономит igcc

[**Четыре новые правки Qt на трёх машинах**](bench/edit/three/#правки-в-qt-515) · [Сравнение по времени](bench/edit/three/fresh-ru.svg) · [Debug, Release и RelWithDebInfo](bench/edit/three/configs-ru.svg)

[**45 сборок на трёх машинах**](releases/0.4.0/fleet/#gcc-igcc-и-clang-на-пяти-проектах) · [Сумма по пяти проектам](releases/0.4.0/fleet/totals-ru.svg) · [Qt с Clang](releases/0.4.0/github/qt.svg) · [Как повторить на Debian](bench/fleet/)

На **oneTBB, Protobuf, OpenSSL, FFmpeg и OpenCV** igcc показал наименьшее время во всех десяти сравнениях на x86. На ARM64 Clang выиграл в OpenSSL и FFmpeg, а по сумме пяти сборок опередил igcc на 6,1 с. На каждую комбинацию приходится один запуск. [Параметры и проверки](bench/fleet/README.md)

Сравниваем время ожидания сборки. Скорость выполнения готового приложения здесь не измеряется.

| Задача | GCC 14.2 | igcc 0.4.0 | Экономия |
|---|---:|---:|---:|
| [Qt 6.8.2 с нуля](releases/0.4.0/github/) · первая пара, 8 691 компиляция | 36 мин 47,02 с | 32 мин 15,53 с | **12,3%** |
| [Правки C++, QML и заголовка](releases/0.4.0/github/real-edits.json) | 8,006 с | 7,469 с | **6,7%** |
| [Qt 6.8.2 на виртуальной ARM64](releases/0.4.0/github/README.md#qt-на-arm64) · 8 648 компиляций | 1 ч 49 мин 10 с | 1 ч 17 мин 25 с | **29,1%** |
| [Только Qt Core на Core i3 M 380](releases/0.4.0/github/x86/qt.svg) · 358 компиляций | 485,78 с | 430,65 с | **11,3%** |
| [Тяжёлые шаблоны Qt](releases/0.4.0/) · 65 файлов, Ryzen 5 3600 | 38,24 с | 30,36 с | **20,6%** |
| [Qt на Core i3 M 380](releases/0.4.0/intel/qt-direct040.json) · 17 файлов | 91,93 с | 77,16 с | **16,1%** |
| [Qt на ARM64](releases/0.4.0/arm64/qt-direct040.json) · 17 файлов | 35,76 с | 31,50 с | **11,9%** |

В первых двух строках семь модулей Qt с тестами и примерами на Ryzen, Ninja `-j10`. Из 8 691 компиляции 4 184 приходятся на сгенерированные файлы. Для правок взяли медиану четырёх замеров каждого вида и сложили три медианы. Во [второй серии с шестью порядками запуска](releases/0.4.0/github/real-three-edits.json) получились 7,995 с у GCC, 7,412 с у igcc и 12,444 с у Clang. Для Clang Qt выбрал другие флаги оптимизации Debug. Все три сборки прошли 24 выбранных теста CTest. [Методика и журналы](releases/0.4.0/github/) · [Как повторить](bench/github/)

Для полной конфигурации Qt на ARM64 и цели Core на ноутбуке есть по одной паре с `-j4`. На виртуальной машине GCC шёл первым. На разницу могли повлиять загрузка хоста и файловый кеш. Сравнивай компиляторы внутри одной строки. [Время с активными компиляциями и без них](releases/0.4.0/github/occupancy.svg) · [Выбор целей Ninja](releases/0.4.0/github/qt-targets.svg)

**Где медленнее.** На [9 000 маленьких файлах](releases/0.4.0/scale/) первое заполнение кэша заняло 30,36 с. У GCC без кэша ушло 22,79 с, у GCC с ccache — 30,62 с. При восстановлении готовых объектов у igcc получилось 6,30 с, у GCC с ccache — 5,82 с. Восстановление объектов, сборку после правки и пустой запуск Ninja считаем отдельно.

### Что изменено и где границы

Внутри пакета собственные `cc1` и `cc1plus` на базе GCC 14.2 из Debian. Для их сборки используем Clang 19, профилирование, ThinLTO и BOLT. Меняем [обход объявлений C++](review/scopes/), [сканирование текста](review/simd/REVIEW.md) и [управление памятью](review/gc/LIMITS.md). В сравнительных замерах Clang также выступает самостоятельным компилятором.

- `IGCC_TRACE=1` показывает выбор компилятора, кэша, канала и линковщика.
- `IGCC_CACHE=0` выключает внутреннее использование ccache. `IGCC_LD=system` оставляет системный выбор линковщика.
- `IGCC_DISABLE=1` передаёт вызов штатному GCC 14. OpenMP, OpenACC, плагины, собственные specs и файлы ответов автоматически идут через системный компилятор.

В тяжёлом Debug-тесте на Ryzen пик памяти одного процесса вырос с 595 до 702 МиБ. При внутреннем сбое в пилоте могут пропадать имена функций в стеке. В HarfBuzz нашли [одно расхождение в три байта](review/qt-codegen/hb-blob.md). Опытное исправление в 0.4.0 не входит.

**Цель 1.0** — ускорение вдвое с нуля и впятеро после свежих правок без PCH. До неё ещё есть работа.

**В лаборатории · amd64.** [Экспериментальная сборка](review/options/) сократила время компиляции восьми файлов Qt 6 на **18,83%** относительно GCC 14.2 в Debian (23,25 → 18,87 с). В отдельном сравнении с igcc 0.4.0 экономия составила 3,08%. Небольшой проект Qt 5 в Debug собрался за 9,87 с против 13,06 с у GCC, после правки одного файла — за 2,49 с против 3,37 с. Без PCH и попаданий в кеш. [Сравнение трёх компиляторов](review/options/visibility/qt-ru.svg) · [Проверки совместимости](review/options/visibility/dejagnu/).

[Сборка amd64](docs/AMD64-BUILD.md) · [Сборка ARM64](docs/BUILD.md) · [Дорожная карта](ROADMAP.md) · [Ревью GCC](review/STATUS.md) · [Как помочь](CONTRIBUTING.md) · [Лицензии](NOTICE.md)
