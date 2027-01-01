# igcc · Faster C and C++ builds with GNU GCC

**Build the same CMake project with GCC 16.2 on Debian 13.** In one clean Qt 6.8.2 build with 8,691 C and C++ compilations, igcc took **31 min 54 s** and Debian GCC 16.2 took **36 min 14 s**. That saved **260.20 s (12.0%)** on a Ryzen 5 3600 with the same mold linker, without precompiled headers, unity builds or an object cache.

[**Download the 0.5 preview**](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2) · [First build and IDE setup](docs/QUICKSTART.md) · [Measurements](next/results/qt6/) · [**C++ sources**](compiler/) · [How igcc works](docs/COMPILER.md) · [**По-русски ↓**](#по-русски)

- **Keep your build files.** Choose `igcc` and `ig++` in a separate build directory. CMake identifies the native compiler as GNU 16.2.0.
- **Switch the tools together.** [`igcc-env make -j2`](next/environment/) selects the GCC drivers, archive wrappers and coverage tools for one command. It also works with a fresh CMake build.
- **Keep the system compiler.** igcc ships its own compiler, C++ headers and runtime libraries. The Debian GCC, system linker and default library paths stay in place.
- **Use one amd64 package on old and new CPUs.** The scanner chooses SSE2 or AVX2 at runtime. We also test the [Core i3 without AVX](next/results/qt6/intel/). ARM64 has a separate native package.
- **Compile large C++ files faster.** The optional [pilot3 frontend for amd64](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-pilot3) built 14 Qt Creator files in **22.73 s vs 25.04 s** with igcc exp2 at `-j12`. That saved 9.21% with about 492 MiB more peak anonymous memory. [A 47-object target including linking](next/experiments/leafpilot/results/) saved 1.22–2.39%. Both tests ran without PCH or a cache. [Try pilot3](docs/QUICKSTART.md#try-the-pilot3-compiler)
- **Recover objects after shared header changes.** [igcc-edits for amd64](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-edits2) cut four linked Qt Creator rebuilds from **29.92 to 11.28 s** against the usual igcc cache policy at `-j12`. Two saves did not change object bytes. The cold build cost an extra 1.22 s in that sequence. [See all cases](next/experiments/editcache/results/) · [Try it with CMake](docs/QUICKSTART.md#rebuild-after-a-shared-header-changes)
- **Reuse parsed Qt headers.** On a [48-object component of Qt Creator](next/angles/RESULTS.md), the [lab6 add-on for amd64](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab6) with `--angles --overlap` took **78.35 s vs 132.20 s** for a clean Debug build and **12.49 s vs 26.95 s** for four linked edits on a Core i3 without AVX. Medians of four runs against GNU GCC 16.2 at `-j2`. [Try it with verification](docs/QUICKSTART.md#faster-rebuilds-with-igcc-lab).
- **Rebuild static libraries faster.** On Ryzen, [16 edits to one Qt Creator component](next/experiments/archive_index/) took 31.89 s with GNU 16.2, 11.23 s with lab6 and **7.41 s with lab6 plus [igcc-archive](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-ar1)**. All three used the same linker. This separate amd64 CMake add-on also works with ordinary GCC.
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

[**Lab6 on Qt Creator**](next/angles/RESULTS.md) compares a prototype on Ryzen with the packaged build on Core i3. Each panel has its own GNU baseline. Both use the same modified `cc1plus`. The gain depends on how many files begin with a shared header and how long the edit session stays open.

[![Qt Creator component, clean build and four relinks on two CPUs](next/angles/lab6-en.svg)](next/angles/RESULTS.md)

[**Lab5 on Qt Quick**](next/headers/RESULTS.md) was faster in all six paired builds and 24 paired edits in this test. These are four distinct edits repeated six times on one machine. The package also offers `--keep` for a selected C++ file and `--guards` for headers protected by simple macros. Start with `--check` on a trusted project. Its independent compilations cost extra time.

[![Qt Quick build and four edits with the lab5 package](next/headers/qml-en.svg)](next/headers/RESULTS.md)

[How repeatable were the lab4 results?](next/results/repeatability/) In 170 paired rebuilds with linking, lab4 beat GCC 16.2 on all 170 and ig++ exp2 on 159. All eleven slower edits against exp2 were the first change of a session. The sample repeats 26 edits on three workloads.

[**The optional lab4 session for CMake and Ninja**](next/debug/RESULTS.md) can share header parsing between files in a Debug build. On a later edit, `--overlap` lets the assembler start while the compiler is still writing output. We used two CPU threads, mold and no PCH or object cache. These are medians of four runs per compiler on two small projects. Start with [`--check` in a fresh directory](next/debug/). Lab4 also includes the [lab3 header selection fix](next/experiments/search/).

[![Clean Debug builds and edits including links in Qt Creator sdktool and Qt Quick](next/debug/debug-en.svg)](next/debug/RESULTS.md)

[Check your project before compiling](docs/QUICKSTART.md#faster-rebuilds-with-igcc-lab). Run `igcc-lab-plan build --assume-igxx --guards` on an existing CMake compilation database. On the [saved Qt database](next/headers/COVERAGE.md) the number of commands eligible for shared parsing rose from 891 to 1,716 out of 8,691. Actual reuse depends on the files at compile time.

**The full Qt build with ordinary ig++ (8,691 compilations).** The median after a C++ change was **2.198 s for GCC and 2.073 s for igcc**. The corresponding QML times were 2.320 and 2.209 s. A header edit took 3.504 and 3.295 s. Twelve runs per edit with Ninja targeting `all`, rebuilding 1, 2 and 10 objects respectively. All three builds passed the 24 selected Qt tests.

The full build includes code generators, tests, examples and linking. The CMake configure step is outside the timer. Qt chooses most optimization flags itself, including different settings for Clang. [Read the conditions, diagnostic checks and object comparisons](next/results/qt6/). A single clean pair gives a result for this machine and this workload. [Smaller repeated trials](next/results/) cover Debug, Release and caching.

The default driver can use ccache and add `-pipe` for eligible commands. To measure just the compiler, set `IGCC_CACHE=0 IGCC_PIPE=0` and match the linkers. Use `IGCC_LD=mold` to request an installed mold, or select the linker in your build system.

## Inside the compiler

**[Browse the changed GCC files](compiler/)** · [C launcher](src/igcc.c#L207) · [C++ types](compiler/exp2/gcc/cp/decl2.cc#L3184) · [AVX2 scanner](compiler/exp2/libcpp/lex.cc#L294) · [Parser changes](compiler/changes/parser.patch)

The package contains a modified build of GNU GCC. Profile-guided optimization, ThinLTO and BOLT optimize the compiler executables. The [six source changes](next/PORTING.md) cover C++ type visibility, x86 target attributes, input scanning, memory management, diagnostics and PCH descriptor handling. Your target CPU and optimization level still come from your own build flags. [Inspect the code review](next/review/) and [run the tests](next/tests/).

[Register allocation experiments](next/experiments/leafpilot/stackx/results/) · Three GCC backend changes saved **2.29%** on 14 Qt Creator files before BOLT and **3.55%** with separate BOLT profiles, compared with controls built the same way. A 47-object build with linking saved **1.22%** at `-O2 -g` against the matched BOLT control. These changes are still experimental.

[Rebuilding after a shared Qt header changes](next/experiments/regions/featurecompare/) · After editing a C++ function and the Qt `datestring` option together, a linked rebuild at `-j2` took **29.64 s with GCC, 10.16 s with ccache and 5.16 s with our selective index**. Three of 47 objects changed. With 12 jobs the same comparison took 9.49, 5.00 and 3.90 s. Recording the index added 2.77 s to the first build at `-j12`. This research prototype requires a frozen project and is separate from the packages.

[Inside the C++ frontend](next/experiments/earlypaired/) · A class lookup shortcut cut median frontend time by 0.58% on three Qt files and 0.37% on [six heavier files](next/experiments/qtscreen/) using a single x86-64 compiler image. [A separate counter run](next/experiments/bindingcounts/) checked all 768,800 predicted misses against the original lookup.

[Research into faster rebuilds](next/experiments/resume/) · In a small Qt 5 and Eigen application, eight local edits took a median of 0.390 s to rebuild and link, down from 1.214 s. This experimental compiler keeps parsed headers in memory. The first build and a header change cost extra time. [Sharing headers across sources](next/experiments/siblings/) and [continuing inside private headers](next/experiments/nested/) also improved clean builds. [See the lab1 four-way comparison](next/lab/RESULTS.md) with the original GNU C++ engine and the released package. Ordinary `ig++` builds keep their existing behavior.

This preview targets native 64-bit C and C++ on Linux. Rebuild PCH, C++ modules, LTO objects and GCC plugins for the selected compiler. Test your own application before switching a production build. [Known limits and build instructions](next/BUILD.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md)

[GPL-3.0-or-later](LICENSE) applies to original igcc code unless specified otherwise. See [notices and matching sources](NOTICE.md) for the bundled components and GCC Runtime Library Exception.

---

## По-русски

**Тот же проект на CMake можно собирать ускоренным GCC 16.2.** На Ryzen 5 3600 чистая сборка Qt 6.8.2 с 8 691 компиляцией заняла **31 мин 54 с** у igcc и **36 мин 14 с** у Debian GCC 16.2. В этом прогоне сэкономили **260,20 с (12,0%)**. В обоих запусках использовали один и тот же mold. Отключили предкомпилированные заголовки, объединение исходников и кеш объектов.

[**Скачать предварительную версию 0.5**](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2) · [Пошаговое руководство](GUIDE.ru.md) · [Результаты на Qt](next/results/qt6/#по-русски) · [**Исходники C++**](compiler/#по-русски) · [Как работает igcc](docs/COMPILER.md#по-русски) · [Ревью GCC](next/review/)

- **Исходники и CMakeLists.txt можно оставить прежними.** Выбери `igcc` и `ig++` для новой папки сборки. CMake определит GNU 16.2.0.
- **Можно переключить сразу весь комплект GCC.** [`igcc-env make -j2`](next/environment/#по-русски) выбирает компиляторы, утилиты для архивов и проверки покрытия на одну команду. Для CMake достаточно новой папки сборки.
- **Системный GCC остаётся на месте.** У igcc свои заголовки C++, компилятор и библиотеки. Можно в любой момент открыть старую папку сборки.
- **Один пакет amd64 подходит разным процессорам.** При запуске сканер выбирает SSE2 или AVX2. Есть отдельная [проверка на Core i3 без AVX](next/results/qt6/intel/#по-русски). Для ARM64 есть отдельный пакет.
- **Ускорь компиляцию тяжёлых файлов C++.** С [дополнением pilot3 для amd64](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-pilot3) 14 файлов Qt Creator собрались за **22,73 с вместо 25,04 с** на igcc exp2 при `-j12`. Экономия времени составила 9,21%, пик анонимной памяти вырос примерно на 492 МиБ. [На 47 объектах с линковкой](next/experiments/leafpilot/results/#по-русски) выигрыш составил 1,22–2,39%. Оба опыта прошли без PCH и кеша. [Запуск pilot3](docs/QUICKSTART.md#как-попробовать-pilot3)
- **Переиспользуй объекты после правок общего заголовка.** На библиотеке Qt Creator [igcc-edits для amd64](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-edits2) сократил время четырёх пересборок с линковкой **с 29,92 до 11,28 с** по сравнению со штатной стратегией кеша igcc при `-j12`. Две правки не изменили объекты. Первая сборка в этой серии заняла на 1,22 с больше. [Все замеры](next/experiments/editcache/results/#по-русски) · [Запуск из CMake](docs/QUICKSTART.md#пересборка-после-изменения-общего-заголовка)
- **Разбирай общие заголовки Qt один раз для нескольких файлов.** На [компоненте Qt Creator из 48 объектных файлов](next/angles/RESULTS.md#по-русски) [дополнение lab6 для amd64](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab6) с `--angles --overlap` сократило чистую Debug-сборку со **132,20 до 78,35 с**, а четыре пересборки с линковкой с **26,95 до 12,49 с**. Медианы четырёх прогонов на Core i3 без AVX против GNU GCC 16.2 при `-j2`. [Как запустить с проверкой](docs/QUICKSTART.md#быстрая-пересборка-с-igcc-lab).
- **Быстрее пересобирай статические библиотеки.** На Ryzen [16 правок компонента Qt Creator](next/experiments/archive_index/#по-русски) заняли 31,89 с на GNU 16.2, 11,23 с на lab6 и **7,41 с при сочетании lab6 и [igcc-archive](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-ar1)**. Линковщик везде один. Это отдельное дополнение CMake для amd64, которое работает и с обычным GCC.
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

[**Lab6 на компоненте Qt Creator**](next/angles/RESULTS.md#по-русски) показывает прототип на Ryzen и готовый пакет на Core i3. На каждом процессоре отдельно замерили обычный GNU GCC. В прототипе и пакете работает один и тот же изменённый `cc1plus`. Выигрыш зависит от общих заголовков в начале файлов и от того, сколько правок ты успел сделать за открытый сеанс.

[![Компонент Qt Creator, чистая сборка и четыре пересборки на двух процессорах](next/angles/lab6-ru.svg)](next/angles/RESULTS.md#по-русски)

[**Lab5 на Qt Quick**](next/headers/RESULTS.md#по-русски) выиграл все шесть парных сборок и 24 пересборки в этом тесте. Это четыре разные правки, каждую повторили шесть раз на одном компьютере. Ещё есть флаг `--keep` для одного выбранного файла C++ и `--guards` для заголовков с простыми защитными макросами. На своём проекте начни с `--check`. Независимая сверка займёт дополнительное время.

[![Сборка Qt Quick и четыре правки с пакетом lab5](next/headers/qml-ru.svg)](next/headers/RESULTS.md#по-русски)

[Насколько устойчивы результаты lab4](next/results/repeatability/#по-русски). Проверили 26 разных правок в трёх задачах. С повторами получилось 170 парных замеров с линковкой. lab4 обошёл GCC 16.2 во всех 170, а обычный ig++ exp2 в 159. Все 11 проигрышей exp2 пришлись на первую правку в сеансе.

[**Опытная сессия lab4 для CMake и Ninja**](next/debug/RESULTS.md#по-русски) позволяет разным файлам в Debug использовать общий разбор заголовков. При следующих правках флаг `--overlap` разрешает ассемблеру начать работу, пока компилятор дописывает результат. Оба небольших проекта собирали в два потока с mold, без PCH и кеша объектов. На графике медианы четырёх запусков каждого варианта. Начни [с `--check` в новой папке сборки](next/debug/#по-русски). В lab4 также вошло [исправление lab3 для ссылок на заголовки](next/experiments/search/#по-русски).

[![Сборка Debug с нуля и правки с линковкой в sdktool из Qt Creator и Qt Quick](next/debug/debug-ru.svg)](next/debug/RESULTS.md#по-русски)

[Проверь свой проект до компиляции](docs/QUICKSTART.md#быстрая-пересборка-с-igcc-lab). Команда `igcc-lab-plan build --assume-igxx --guards --lang ru` прочитает базу команд CMake. В [сохранённом проекте Qt](next/headers/COVERAGE.md#по-русски) число кандидатов на совместный разбор выросло с 891 до 1 716 из 8 691. Итоговое решение компилятор принимает во время сборки.

**Пересборка полного Qt через обычный ig++ (8 691 компиляция при сборке с нуля).** Медиана для C++ составила **2,198 с на GCC и 2,073 с на igcc**. Для QML получили 2,320 и 2,209 с, для заголовка 3,504 и 3,295 с. По 12 запусков на каждую правку с целью Ninja `all`. Пересобирались 1, 2 и 10 объектов соответственно. Все три сборки прошли по 24 выбранных теста Qt.

Полная сборка включает генераторы кода, тесты, примеры и линковку. Время настройки CMake считаем отдельно. Qt сам выбирает часть флагов, причём для Clang они отличаются. Подробности, сравнение предупреждений и объектных файлов есть [в отчёте по Qt](next/results/qt6/#по-русски). Один парный прогон характеризует конкретный проект на этом железе. [Небольшие повторные серии](next/results/) охватывают Debug, Release и работу с кешем.

По умолчанию для подходящих команд драйвер может подключать ccache и `-pipe`. Для проверки самого компилятора задай `IGCC_CACHE=0 IGCC_PIPE=0` и выбери одинаковые линковщики. Включить установленный mold можно через `IGCC_LD=mold` или в настройках проекта.

### Что внутри

**[Готовые файлы GCC с нашими изменениями](compiler/#по-русски)** · [Запуск на C](src/igcc.c#L207) · [Типы C++](compiler/exp2/gcc/cp/decl2.cc#L3184) · [Сканер AVX2](compiler/exp2/libcpp/lex.cc#L294) · [Правки парсера](compiler/changes/parser.patch)

В пакете собственная сборка GNU GCC. Профиль выполнения, ThinLTO и BOLT ускоряют программы самого компилятора. [Шесть групп изменений](next/PORTING.md) затрагивают видимость типов C++, атрибуты процессора x86, чтение исходников, работу с памятью, диагностику и закрытие файла PCH. Процессор и уровень оптимизации твоего приложения по-прежнему задаются флагами проекта.

[Опыты с распределением регистров](next/experiments/leafpilot/stackx/results/#по-русски) · На 14 файлах Qt Creator три изменения в GCC сократили время на **2,29%** до BOLT и на **3,55%** с отдельными профилями BOLT. На 47 объектах с линковкой при `-O2 -g` выигрыш с BOLT составил **1,22%**. Для каждого сравнения контрольный компилятор собран тем же способом. Изменения пока экспериментальные.

[Пересборка после правки общего заголовка Qt](next/experiments/regions/featurecompare/#по-русски) · После одновременной правки функции C++ и параметра Qt `datestring` сборка с линковкой на двух задачах заняла **29,64 с у GCC, 10,16 с с ccache и 5,16 с с выборочным индексом**. Изменились три объекта из 47. При 12 задачах получили 9,49, 5,00 и 3,90 с. Первичная запись индекса при `-j12` добавила 2,77 с. Прототип требует фиксированного окружения проекта и пока в пакеты не входит.

[Поиск имён в классах C++](next/experiments/earlypaired/) · В одной сборке компилятора для x86-64 ускоренный поиск сократил медианное время работы `cc1plus` на 0,58% на трёх файлах Qt и на 0,37% на [шести более тяжёлых](next/experiments/qtscreen/). В [отдельном опыте со счётчиками](next/experiments/bindingcounts/) проверили все 768 800 предсказанных промахов исходным поиском GCC.

[Эксперимент с пересборкой](next/experiments/resume/) · На небольшом приложении с Qt 5 и Eigen медиана времени пересборки с линковкой после восьми локальных правок сократилась с 1,214 до 0,390 с. Опытная версия держит разобранные заголовки в памяти. Первый запуск и правка заголовка требуют дополнительных затрат. На чистой сборке помогли [общий разбор для разных исходников](next/experiments/siblings/) и [продолжение внутри заголовка](next/experiments/nested/). В [сравнении для lab1](next/lab/RESULTS.md#по-русски) проверили четыре варианта с GCC 16.2. Обычные сборки через `ig++` работают как прежде.

Версия рассчитана на нативную сборку C и C++ под 64-битным Linux. При смене компилятора пересобери PCH, модули C++, объекты LTO и плагины GCC. Перед переходом проверь собственное приложение. [Сборка из исходников](next/BUILD.md) · [Проверки](next/tests/) · [Дорожная карта](ROADMAP.md)

Собственный код igcc распространяется по [GPL-3.0-or-later](LICENSE), если в конкретном файле не сказано иначе. Условия для компонентов GCC, исключение для библиотек и соответствующие исходники описаны в [NOTICE.md](NOTICE.md).
