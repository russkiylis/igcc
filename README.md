# igcc · Faster C and C++ builds with GNU GCC

**Build the same CMake project with GCC 16.2 on Debian 13.** In one clean Qt 6.8.2 build with 8,691 C and C++ compilations, igcc took **31 min 54 s** and Debian GCC 16.2 took **36 min 14 s**. That saved **260.20 s (12.0%)** on a Ryzen 5 3600 with the same mold linker, without precompiled headers, unity builds or an object cache.

[**Download the 0.5 preview**](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2) · [First build and IDE setup](docs/QUICKSTART.md) · [Measurements](next/results/qt6/) · [Source changes](next/PORTING.md) · [**По-русски ↓**](#по-русски)

- **Keep your build files.** Choose `igcc` and `ig++` in a separate build directory. CMake identifies the native compiler as GNU 16.2.0.
- **Keep the system compiler.** igcc ships its own compiler, C++ headers and runtime libraries. The Debian GCC, system linker and default library paths stay in place.
- **Use one amd64 package on old and new CPUs.** The scanner chooses SSE2 or AVX2 at runtime. We also test the [Core i3 without AVX](next/results/qt6/intel/). ARM64 has a separate native package.
- **Rebuild as you edit.** [igcc-lab for amd64](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab3) can keep parsed headers in memory. With [a separate CMake profile](docs/QUICKSTART.md#faster-rebuilds-with-igcc-lab), 12 edits across two files in Qt Creator’s sdktool took **8.41 s** including all links, down from **16.23 s** with ig++ exp2 and **25.13 s** with GCC 16.2 at `-O0 -g0`.
- **Measure your real edits.** [igcc-pilot](pilot/) compares clean builds, edits and cache hits. [igcc-log](feedback/) records failures locally when enabled. Nothing is uploaded automatically.

[![Qt build and incremental changes in C++, QML and a header](next/results/qt6/ryzen/qt-en.svg)](next/results/qt6/)

## Install

**Experimental release for Debian 13.** It replaces a previous `igcc` package. Keep its installer if you want to downgrade. The earlier [0.4.0 pilot](https://github.com/russkiylis/igcc/releases/tag/v0.4.0) uses GCC 14.

| CPU | Debian package | Matching source |
|---|---|---|
| Intel / AMD x86-64 | [amd64.deb](https://github.com/russkiylis/igcc/releases/download/v0.5.0-exp2/igcc_0.5.0.exp2_amd64.deb) | [amd64_source.tar.xz](https://github.com/russkiylis/igcc/releases/download/v0.5.0-exp2/igcc_0.5.0.exp2_amd64_source.tar.xz) |
| ARM64 | [arm64.deb](https://github.com/russkiylis/igcc/releases/download/v0.5.0-exp2/igcc_0.5.0.exp2_arm64.deb) | [arm64_source.tar.xz](https://github.com/russkiylis/igcc/releases/download/v0.5.0-exp2/igcc_0.5.0.exp2_arm64_source.tar.xz) |

~~~sh
(
  set -eu
  base=https://github.com/russkiylis/igcc/releases/download/v0.5.0-exp2
  deb="igcc_0.5.0.exp2_$(dpkg --print-architecture).deb"
  curl -fLO "$base/$deb"
  curl -fLO "$base/$deb.sha256"
  sha256sum -c "$deb.sha256"
  sudo apt install "./$deb"
  ig++ -dumpfullversion
)
~~~

## First build

Run these commands at the root of a CMake project with Ninja installed. Pick a new directory and keep your normal build type. `igcc-run` makes the private runtime available to a command and its children, including any programs CMake compiles and runs during configuration.

~~~sh
CC=igcc CXX=ig++ igcc-run cmake -S . -B build-igcc -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_UNITY_BUILD=OFF \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON
igcc-run cmake --build build-igcc -j4
igcc-run ctest --test-dir build-igcc --output-on-failure
~~~

[Terminal](docs/QUICKSTART.md#terminal) · [CLion](docs/QUICKSTART.md#clion) · [Qt Creator](docs/QUICKSTART.md#qt-creator) · [VS Code](docs/QUICKSTART.md#vs-code) · [Options](docs/QUICKSTART.md#options) · [Timing and charts](docs/QUICKSTART.md#timing-and-charts)

Use `ig++ -std=c++17` for C++17 on the new engine. Use `ig++-13`, `ig++-14` or `ig++-15` if a project needs a specific earlier GNU compiler. Those names delegate to a separately installed compiler of that version. Only the 16.2 engine has igcc's optimizations. GCC 16 defaults to GNU C++20. Newer language features follow [GCC's support table](https://gcc.gnu.org/projects/cxx-status.html).

To go back, use your existing GCC build directory. To uninstall, run `sudo apt remove igcc`. Applications which use newer symbols in libstdc++ still need a compatible runtime on the deployment machine.

## What the measurements cover

[**The optional lab3 session for CMake and Ninja**](next/editor/RESULTS.md) can reuse a common header across files or keep the parser ready for repeated edits to one file. We timed Qt Creator’s sdktool on two CPU threads. Each edit rebuilt one object and linked the application. The first edit can cost extra. With `-g` the session took slightly longer than ig++ exp2 on a clean build. Try [`--check` in a fresh build directory](next/editor/) first. Lab3 [fixes a stale header issue](next/experiments/search/) in lab2.

[![Qt Creator sdktool, clean build and 12 edit-and-link cycles with and without debug symbols](next/editor/sdktool-en.svg)](next/editor/RESULTS.md)

**The full Qt build with ordinary ig++ (8,691 compilations).** The median after a C++ change was **2.198 s for GCC and 2.073 s for igcc**. The corresponding QML times were 2.320 and 2.209 s. A header edit took 3.504 and 3.295 s. Twelve runs per edit with Ninja targeting `all`, rebuilding 1, 2 and 10 objects respectively. All three builds passed the 24 selected Qt tests.

The full build includes code generators, tests, examples and linking. The CMake configure step is outside the timer. Qt chooses most optimization flags itself, including different settings for Clang. [Read the conditions, diagnostic checks and object comparisons](next/results/qt6/). A single clean pair gives a result for this machine and this workload. [Smaller repeated trials](next/results/) cover Debug, Release and caching.

The default driver can use ccache and add `-pipe` for eligible commands. To measure just the compiler, set `IGCC_CACHE=0 IGCC_PIPE=0` and match the linkers. Use `IGCC_LD=mold` to request an installed mold, or select the linker in your build system.

## Inside the compiler

The package contains a modified build of GNU GCC. Profile-guided optimization, ThinLTO and BOLT optimize the compiler executables. The [six source changes](next/PORTING.md) cover C++ type visibility, x86 target attributes, input scanning, memory management, diagnostics and PCH descriptor handling. Your target CPU and optimization level still come from your own build flags. [Inspect the code review](next/review/) and [run the tests](next/tests/).

[Research into faster rebuilds](next/experiments/resume/) · In a small Qt 5 and Eigen application, eight local edits took a median of 0.390 s to rebuild and link, down from 1.214 s. This experimental compiler keeps parsed headers in memory. The first build and a header change cost extra time. [Sharing headers across sources](next/experiments/siblings/) and [continuing inside private headers](next/experiments/nested/) also improved clean builds. [See the lab1 four-way comparison](next/lab/RESULTS.md) with the original GNU C++ engine and the released package. Ordinary `ig++` builds keep their existing behavior.

This preview targets native 64-bit C and C++ on Linux. Rebuild PCH, C++ modules, LTO objects and GCC plugins for the selected compiler. Test your own application before switching a production build. [Known limits and build instructions](next/BUILD.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md)

[GPL-3.0-or-later](LICENSE) applies to original igcc code unless specified otherwise. See [notices and matching sources](NOTICE.md) for the bundled components and GCC Runtime Library Exception.

---

## По-русски

**Тот же проект на CMake можно собирать ускоренным GCC 16.2.** На Ryzen 5 3600 чистая сборка Qt 6.8.2 с 8 691 компиляцией заняла **31 мин 54 с** у igcc и **36 мин 14 с** у Debian GCC 16.2. В этом прогоне сэкономили **260,20 с (12,0%)**. В обоих запусках использовали один и тот же mold. Отключили предкомпилированные заголовки, объединение исходников и кеш объектов.

[**Скачать предварительную версию 0.5**](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2) · [Пошаговое руководство](GUIDE.ru.md) · [Результаты на Qt](next/results/qt6/#по-русски) · [Ревью GCC](next/review/)

- **Исходники и CMakeLists.txt можно оставить прежними.** Выбери `igcc` и `ig++` для новой папки сборки. CMake определит GNU 16.2.0.
- **Системный GCC остаётся на месте.** У igcc свои заголовки C++, компилятор и библиотеки. Можно в любой момент открыть старую папку сборки.
- **Один пакет amd64 подходит разным процессорам.** При запуске сканер выбирает SSE2 или AVX2. Есть отдельная [проверка на Core i3 без AVX](next/results/qt6/intel/#по-русски). Для ARM64 есть отдельный пакет.
- **Быстрее проверяй правки.** [igcc-lab для amd64](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab3) сохраняет в памяти уже разобранные заголовки. В [отдельном профиле CMake](docs/QUICKSTART.md#быстрая-пересборка-с-igcc-lab) 12 правок в двух файлах sdktool из Qt Creator с линковкой заняли **8,41 с**. У обычного ig++ exp2 вышло **16,23 с**, у GCC 16.2 — **25,13 с**. Во всех трёх случаях использовали `-O0 -g0`.
- **Скорость можно проверить на своих правках.** [igcc-pilot](pilot/) сравнивает сборки и пересборки. [igcc-log](feedback/) по желанию сохраняет ошибки локально. Автоматической отправки нет.

[![Время сборки Qt и пересборки после изменений C++, QML и заголовка](next/results/qt6/ryzen/qt-ru.svg)](next/results/qt6/#по-русски)

### Установка

**Предварительный выпуск для Debian 13.** Он заменит ранее установленный пакет `igcc`. Сохрани старый deb, если хочешь иметь возможность откатиться. [Предыдущая версия 0.4.0](https://github.com/russkiylis/igcc/releases/tag/v0.4.0) работает на GCC 14.

| Процессор | Пакет Debian | Соответствующие исходники |
|---|---|---|
| Intel / AMD x86-64 | [amd64.deb](https://github.com/russkiylis/igcc/releases/download/v0.5.0-exp2/igcc_0.5.0.exp2_amd64.deb) | [amd64_source.tar.xz](https://github.com/russkiylis/igcc/releases/download/v0.5.0-exp2/igcc_0.5.0.exp2_amd64_source.tar.xz) |
| ARM64 | [arm64.deb](https://github.com/russkiylis/igcc/releases/download/v0.5.0-exp2/igcc_0.5.0.exp2_arm64.deb) | [arm64_source.tar.xz](https://github.com/russkiylis/igcc/releases/download/v0.5.0-exp2/igcc_0.5.0.exp2_arm64_source.tar.xz) |

~~~sh
(
  set -eu
  base=https://github.com/russkiylis/igcc/releases/download/v0.5.0-exp2
  deb="igcc_0.5.0.exp2_$(dpkg --print-architecture).deb"
  curl -fLO "$base/$deb"
  curl -fLO "$base/$deb.sha256"
  sha256sum -c "$deb.sha256"
  sudo apt install "./$deb"
  ig++ -dumpfullversion
)
~~~

### Первая сборка

В корне проекта с CMake и установленным Ninja укажи новую папку и свой обычный режим сборки. Команда `igcc-run` подключает библиотеки igcc только для запущенной программы и её дочерних процессов. Это удобно, когда CMake запускает пробные программы при настройке.

~~~sh
CC=igcc CXX=ig++ igcc-run cmake -S . -B build-igcc -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_UNITY_BUILD=OFF \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON
igcc-run cmake --build build-igcc -j4
igcc-run ctest --test-dir build-igcc --output-on-failure
~~~

[Терминал, CMake, CLion, Qt Creator и VS Code](GUIDE.ru.md) · [Флаги, замеры и графики](docs/QUICKSTART.md#по-русски)

Для C++17 на новом компиляторе укажи `ig++ -std=c++17`. Если проекту нужен конкретный старый GCC, выбери `ig++-13`, `ig++-14` или `ig++-15`. Эти команды вызывают настоящий компилятор указанной версии, его нужно установить отдельно. Ускорения igcc действуют на версии 16.2. По умолчанию она использует GNU C++20. Поддержку новых возможностей языка можно проверить [в таблице GCC](https://gcc.gnu.org/projects/cxx-status.html).

Для отката вернись к прежней папке сборки. Удалить пакет можно командой `sudo apt remove igcc`. Если приложение использует новые символы libstdc++, на машине запуска понадобится совместимая библиотека.

### Как читать цифры

[**Опытный режим lab3 для CMake и Ninja**](next/editor/RESULTS.md#по-русски) умеет один раз разобрать общий заголовок для нескольких файлов или сохранить состояние компилятора для следующих правок одного файла. Мы проверили его на sdktool из Qt Creator в два потока. После каждой правки пересобирался один объект и заново шла линковка. На первой правке возможна задержка. С `-g` чистая сборка заняла чуть больше времени, чем у обычного ig++ exp2. Начни [с `--check` в новой папке сборки](next/editor/#по-русски). В lab3 мы [исправили ошибку lab2 при смене ссылок на заголовки](next/experiments/search/).

[![Qt Creator sdktool, сборка с нуля и 12 правок с линковкой в двух режимах отладки](next/editor/sdktool-ru.svg)](next/editor/RESULTS.md#по-русски)

**Пересборка полного Qt через обычный ig++ (8 691 компиляция при сборке с нуля).** Медиана для C++ составила **2,198 с на GCC и 2,073 с на igcc**. Для QML получили 2,320 и 2,209 с, для заголовка 3,504 и 3,295 с. По 12 запусков на каждую правку с целью Ninja `all`. Пересобирались 1, 2 и 10 объектов соответственно. Все три сборки прошли по 24 выбранных теста Qt.

Полная сборка включает генераторы кода, тесты, примеры и линковку. Время настройки CMake считаем отдельно. Qt сам выбирает часть флагов, причём для Clang они отличаются. Подробности, сравнение предупреждений и объектных файлов есть [в отчёте по Qt](next/results/qt6/#по-русски). Один парный прогон характеризует конкретный проект на этом железе. [Небольшие повторные серии](next/results/) охватывают Debug, Release и работу с кешем.

По умолчанию для подходящих команд драйвер может подключать ccache и `-pipe`. Для проверки самого компилятора задай `IGCC_CACHE=0 IGCC_PIPE=0` и выбери одинаковые линковщики. Включить установленный mold можно через `IGCC_LD=mold` или в настройках проекта.

### Что внутри

В пакете собственная сборка GNU GCC. Профиль выполнения, ThinLTO и BOLT ускоряют программы самого компилятора. [Шесть групп изменений](next/PORTING.md) затрагивают видимость типов C++, атрибуты процессора x86, чтение исходников, работу с памятью, диагностику и закрытие файла PCH. Процессор и уровень оптимизации твоего приложения по-прежнему задаются флагами проекта.

[Эксперимент с пересборкой](next/experiments/resume/) · На небольшом приложении с Qt 5 и Eigen медиана времени пересборки с линковкой после восьми локальных правок сократилась с 1,214 до 0,390 с. Опытная версия держит разобранные заголовки в памяти. Первый запуск и правка заголовка требуют дополнительных затрат. На чистой сборке помогли [общий разбор для разных исходников](next/experiments/siblings/) и [продолжение внутри заголовка](next/experiments/nested/). В [сравнении для lab1](next/lab/RESULTS.md#по-русски) проверили четыре варианта с GCC 16.2. Обычные сборки через `ig++` работают как прежде.

Версия рассчитана на нативную сборку C и C++ под 64-битным Linux. При смене компилятора пересобери PCH, модули C++, объекты LTO и плагины GCC. Перед переходом проверь собственное приложение. [Сборка из исходников](next/BUILD.md) · [Проверки](next/tests/) · [Дорожная карта](ROADMAP.md)

Собственный код igcc распространяется по [GPL-3.0-or-later](LICENSE), если в конкретном файле не сказано иначе. Условия для компонентов GCC, исключение для библиотек и соответствующие исходники описаны в [NOTICE.md](NOTICE.md).
