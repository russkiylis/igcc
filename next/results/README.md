# GCC 16.2 measurements

[**Full Qt 6.8.2 builds and real edits**](qt6/) · [How to build](../BUILD.md) · [Source changes](../PORTING.md) · [Validation](validation/) · [По-русски](#как-читать-эти-результаты)

## Installed igcc 0.5.0~exp2 on Ryzen

These repeated tests use the [Qt 5.15 / Eigen / QCustomPlot fixture](../../bench/edit/qt). C++20, Ninja with six jobs, four balanced rounds per compiler, no PCH or unity. A clean build has 18 objects including generated code. A local edit rebuilds one, a public header edit rebuilds 16. Elapsed time includes linking. Every executable runs separately for verification. Configuration is outside the timer.

![Debug elapsed seconds for GCC 16, igcc and Clang](debug-en.svg)

The first two comparisons turn off ccache and automatic pipe. The percentage row measures igcc against Debian GCC 16.2. A negative percentage is a slowdown. All GNU tools use the same assembler, linker and shared C++ runtime. Clang selects its own header paths. Compared with Debian GCC, igcc finished sooner in 12 of 12 paired Debug steps and 12 of 12 Release steps.

[**Debug**](debug-amd64.json)

| Median seconds | Clean | Source edit | Header edit |
| --- | ---: | ---: | ---: |
| Debian G++ 16.2.0 | 11.419 | 3.181 | 10.353 |
| Original GNU 16.2.0 built at -O2 | 14.619 | 4.123 | 13.209 |
| igcc 0.5.0~exp2 | 9.564 | 2.654 | 8.622 |
| Clang 23.1.8 | 16.695 | 4.648 | 14.677 |
| Time saved, % | 16.2 | 16.6 | 16.7 |

[**Release**](release-amd64.json)

| Median seconds | Clean | Source edit | Header edit |
| --- | ---: | ---: | ---: |
| Debian G++ 16.2.0 | 9.413 | 2.566 | 8.437 |
| Original GNU 16.2.0 built at -O2 | 12.396 | 3.451 | 11.119 |
| igcc 0.5.0~exp2 | 8.202 | 2.238 | 7.361 |
| Clang 23.1.8 | 16.380 | 4.520 | 14.356 |
| Time saved, % | 12.9 | 12.8 | 12.7 |

## Cache and linker effects

Here the percentage row compares the driver's automatic ccache and pipe mode with Debian GCC plus ccache. Both use the same linker within each table. The first build fills the cache. A source edit and a shared header edit introduce new work. Undo returns to the previous input. The warm step recompiles a known set after removing the outputs. It is different from asking Ninja to do nothing.

**Default linker** · [**Debug**](cache-amd64.json)

| Median seconds | Clean | Source edit | Undo | Header edit | Warm cache |
| --- | ---: | ---: | ---: | ---: | ---: |
| Debian G++ 16.2.0 | 11.425 | 3.192 | 3.181 | 10.364 | 11.398 |
| Debian G++ 16.2.0 + ccache | 11.550 | 3.225 | 0.300 | 10.492 | 0.379 |
| igcc 0.5.0~exp2 + auto | 9.568 | 2.648 | 0.329 | 8.605 | 0.413 |
| Time saved, % | 17.2 | 17.9 | -9.7 | 18.0 | -8.9 |

**mold 3.0** · [**Debug**](mold-amd64.json)

| Median seconds | Clean | Source edit | Undo | Header edit | Warm cache |
| --- | ---: | ---: | ---: | ---: | ---: |
| Debian G++ 16.2.0 | 11.169 | 2.946 | 2.961 | 10.115 | 11.161 |
| Debian G++ 16.2.0 + ccache | 11.324 | 2.986 | 0.059 | 10.199 | 0.138 |
| igcc 0.5.0~exp2 + auto | 9.294 | 2.388 | 0.060 | 8.342 | 0.140 |
| Time saved, % | 17.9 | 20.0 | -1.5 | 18.2 | -1.7 |

[Same test on the laptop](qt6/intel/#маленькая-пересборка-с-кешем) · [Ryzen link-only trial](link-amd64.json) · [Intel link-only trial](link-intel.json)

## Debian arm64 guest

**Six rounds with exp2**. Release, three parallel jobs. The third row uses the packaged C++ front end. The second row substitutes the same build before BOLT. In the clean pairs the packaged version varied between 17.7% slower and 16.2% faster than Debian, winning four of six. The pre-BOLT median was better on this workload. The spread makes a general speed claim unsafe.

[**Release**](repeat-arm64.json)

| Median seconds | Clean | Source edit | Header edit |
| --- | ---: | ---: | ---: |
| Debian G++ 16.2.0 | 32.485 | 3.370 | 33.523 |
| igcc before BOLT | 28.197 | 3.417 | 30.757 |
| igcc 0.5.0~exp2 | 31.553 | 3.268 | 31.182 |
| Time saved, % | 2.9 | 3.0 | 7.0 |

**Archived exp1 timings.** These early measurements predate the [exception handling fix](validation/). We retained them to show how the results varied. Four rounds per compiler. The ARM guest has different resources and scheduling. Compare compilers within the guest. The percentage row uses Debian GCC 16.2 as the reference. The same compatible GNU assembler is used for each driver.

[**Debug**](debug-arm64.json)

| Median seconds | Clean | Source edit | Header edit |
| --- | ---: | ---: | ---: |
| Debian G++ 16.2.0 | 44.421 | 4.342 | 38.661 |
| Original GNU 16.2.0 built at -O2 | 57.193 | 4.948 | 43.598 |
| igcc 0.5.0~exp1 | 35.605 | 3.894 | 34.929 |
| Time saved, % | 19.8 | 10.3 | 9.7 |

[**Release**](release-arm64.json)

| Median seconds | Clean | Source edit | Header edit |
| --- | ---: | ---: | ---: |
| Debian G++ 16.2.0 | 42.874 | 3.815 | 38.762 |
| Original GNU 16.2.0 built at -O2 | 53.267 | 4.772 | 43.246 |
| igcc 0.5.0~exp1 | 44.386 | 4.097 | 42.485 |
| Time saved, % | -3.5 | -7.4 | -9.6 |

## Final host builds

[Six inputs on Ryzen](rebuilt-amd64.json). Sums of four-run medians were 12.836 s for locally built GNU, 9.066 s for optimized GNU without the source patches, 8.922 s for the earlier candidate and 8.503 s for the final native host. The corresponding [ARM run](rebuilt-arm64.json) gave 14.632 s for GNU, 12.214 s for the optimized original, 11.529 s with patches before BOLT and 11.925 s with BOLT. The ARM results varied appreciably between repetitions. BOLT did not win that particular comparison. These are sequential compiler tasks, including a syntax-only task. They do not measure the speed of an application or a parallel build. Below are the earlier generation and optimization studies.

## Compiler generations

[84 timed steps](first-amd64.json) on the same Ryzen running Debian 13. Median seconds from four balanced rounds of the [Qt 5.15 / Eigen / QCustomPlot fixture](../../bench/edit/qt), Debug, C++20, Ninja with six parallel jobs. A clean build has 18 object files including the Qt meta-object code. One local edit rebuilds one object. The public header edit rebuilds 16. Each build links and runs the program. Configuration is outside the timer. No PCH, unity builds or object cache.

| Compiler | Clean | One source | Public header |
|---|---:|---:|---:|
| Debian G++ 13.5.0 | 12.510 | 3.412 | 11.334 |
| Debian G++ 14.2.0 | 13.269 | 3.591 | 11.991 |
| Debian G++ 15.3.0 | 12.011 | 3.300 | 10.856 |
| Debian G++ 16.2.0 | 11.424 | 3.182 | 10.359 |
| igcc 0.4.1~exp6 based on 14.2 | 10.115 | 2.724 | 9.104 |
| Clang 19.1.7 | 16.169 | 4.506 | 14.284 |
| Clang 23.1.8 | 16.829 | 4.669 | 14.803 |

All seven used the system GNU linker and one GCC 16 runtime at link and run time. Debian 13 Qt imports a C++ ABI symbol missing from the older GCC 13 runtime. The compilers retain their normal headers. The old igcc package was built for GCC 14. The table therefore cannot establish a speedup for igcc based on GCC 16.

[Two more rounds on an older Intel without AVX](versions-intel.json), using three jobs, took the following times. Compare columns within a machine. Different core counts and clock speeds make the absolute times machine-specific.

| Compiler | Clean, s | One source, s |
|---|---:|---:|
| G++ 13.5.0 | 78.590 | 10.313 |
| G++ 14.2.0 | 81.542 | 10.732 |
| G++ 15.3.0 | 74.348 | 9.890 |
| G++ 16.2.0 | 72.993 | 9.642 |
| Clang 23.1.8 | 120.287 | 15.657 |

## What optimizing the compiler alone buys

[Six tasks on unmodified 16.2 sources](control-amd64.json), compiled one at a time. Change only cc1 or cc1plus using the same vanilla GNU 16 driver and headers. Each task has a warm-up and four timed runs per variant with the order reversed in each pair. The first five tasks emitted byte-identical objects. The final task parses the full plotting library without emitting an object.

| Task | g++-14 host build, -O2 | Clang 19 PGO + ThinLTO | Also BOLT |
|---|---:|---:|---:|
| zlib deflate.c | 0.413 | 0.321 | 0.315 |
| Ninja build.cc | 1.651 | 1.230 | 1.205 |
| fmt format.cc | 1.539 | 1.125 | 1.112 |
| Qt plotting client | 3.020 | 2.107 | 2.086 |
| Eigen covariance | 2.183 | 1.542 | 1.518 |
| QCustomPlot syntax | 4.092 | 2.876 | 2.860 |
| **Sum of medians, s** | **12.899** | **9.200** | **9.096** |

Time fell by 29.5% relative to our single-stage GNU build. The first step changes the host compiler, optimization flags, profile and link strategy together. The additional BOLT step lowered the sum by about 1.1%. These times cannot be added to the improvement from upgrading Debian's compiler. The Qt project measurements and the single-file screen use different baselines.

On [arm64](control-arm64.json), the three sums were 15.002, 12.700 and 12.609 seconds. The last two were close. BOLT costs time on a few individual tasks, including the plotting library syntax check.

## How much the six source changes add

[Second series on Ryzen](port-amd64.json). The first two columns use the same front-end binaries as the first and last columns of the previous Ryzen screen. Columns 3 and 4 include the [six changes](../PORTING.md) with a fresh profile from the same training inputs. Each row uses one warm-up and four timed samples in an order reversed between adjacent pairs. Units are seconds.

| Input | Original | Tuned original | Changes + ThinLTO | Changes + ThinLTO + BOLT |
|---|---:|---:|---:|---:|
| zlib deflate.c | 0.414 | 0.317 | 0.323 | 0.315 |
| Ninja build.cc | 1.653 | 1.204 | 1.227 | 1.198 |
| fmt format.cc | 1.537 | 1.117 | 1.127 | 1.108 |
| Qt plotting client | 3.023 | 2.091 | 1.992 | 1.954 |
| Eigen covariance | 2.189 | 1.525 | 1.542 | 1.510 |
| QCustomPlot syntax | 4.105 | 2.861 | 2.540 | 2.488 |
| **Sum of medians** | **12.922** | **9.115** | **8.752** | **8.572** |

Time fell another **6.0%** relative to the tuned original. Most of the difference came from QCustomPlot. All five emitted objects matched across all four variants. The sixth task emitted no object. This screen uses unstripped optimized binaries and a common original driver. Installed-package comparisons use the stripped binaries from the deb and a separate Debian 16.2 baseline.

## Reproduce

Verify the stored samples offline from the repository root.

```sh
python3 -B next/tools/bars.py
python3 -B next/tools/compare.py next/results/release-amd64.json
python3 -B next/tools/extract.py
python3 -B next/tools/compare.py next/results/first-amd64.json
python3 -B next/tools/compare.py next/results/versions-intel.json
python3 -B next/tools/screen.py next/results/control-amd64.json
python3 -B next/tools/screen.py next/results/control-arm64.json
python3 -B next/tools/screen.py next/results/port-amd64.json
```

For the installed package trial use Debian 13 amd64, igcc 0.5.0~exp2 and the dependencies of [the build-and-edit tests](../../bench/edit/). [The manifest](../tools/versions-amd64.json) pins the additional Debian and LLVM packages. The extractor unpacks them without installing them or changing system repositories. Set `UPSTREAM` to the directory with the unpacked Debian benchmark sources.

```sh
python3 -B next/tools/extract.py --with-mold --into "$PWD/build/comparison"
p="$PWD/build/gcc16/vanilla-stage/usr/lib/igcc/toolchains/16"
python3 -B next/tools/compare.py build/new.json --run "$PWD/build/comparison" \
  --modes gcc16 vanilla16 igcc16 clang23 --tool "vanilla16=$p/bin/g++" --config Debug
```

For Release change the output filename and use `--config Release`. The generation comparison predates the switch to 16.2. To replay that series, install the archived GCC 14 build of igcc in a separate test environment and explicitly request `--modes gcc13 gcc14 gcc15 gcc16 igcc14 clang19 clang23`.

To reproduce the host-only comparison, build the unmodified source variant using the [build instructions](../BUILD.md). Set `work` to its build directory.

```sh
p="$work/vanilla-stage/usr/lib/igcc/toolchains/16"
python3 -B next/tools/screen.py build/host-comparison.json --root "$p" --compiler \
  plain="$p/libexec/gcc/$(gcc -dumpmachine)/16" \
  thin="$work/tuned/optimized/gcc" bolt="$work/tuned/bolt/final"
```

## Как читать эти результаты

[Большой Qt и реальные правки](qt6/#по-русски) · [Установка и IDE](../../GUIDE.ru.md) · [Что меняли в GCC](../PORTING.md)

![Время небольших сборок GCC 16, igcc и Clang](debug-ru.svg)

На небольшом проекте Qt 5.15, Eigen и QCustomPlot сравнивали один и тот же код с Debian GCC 16.2. Четыре прохода в чередующемся порядке, без PCH и unity. Собираются 18 объектов, после локальной правки один, после правки общего заголовка 16. Линковка включена во время. Запуск для проверки результата измеряется отдельно. Отрицательный процент означает, что igcc медленнее.

**Ryzen без кеша**. За основу сравнения взят Debian GCC. Исходный GNU, собранный локально через G++ 14 с -O2, показывает, насколько результат зависит от способа сборки самого компилятора.

[**Debug**](debug-amd64.json)

| Медиана, с | С нуля | Новая правка | Общий заголовок |
| --- | ---: | ---: | ---: |
| Debian G++ 16.2.0 | 11,419 | 3,181 | 10,353 |
| Исходный GNU 16.2.0, сборка с -O2 | 14,619 | 4,123 | 13,209 |
| igcc 0.5.0~exp2 | 9,564 | 2,654 | 8,622 |
| Clang 23.1.8 | 16,695 | 4,648 | 14,677 |
| Сокращение времени, % | 16,2 | 16,6 | 16,7 |

[**Release**](release-amd64.json)

| Медиана, с | С нуля | Новая правка | Общий заголовок |
| --- | ---: | ---: | ---: |
| Debian G++ 16.2.0 | 9,413 | 2,566 | 8,437 |
| Исходный GNU 16.2.0, сборка с -O2 | 12,396 | 3,451 | 11,119 |
| igcc 0.5.0~exp2 | 8,202 | 2,238 | 7,361 |
| Clang 23.1.8 | 16,380 | 4,520 | 14,356 |
| Сокращение времени, % | 12,9 | 12,8 | 12,7 |

**Ryzen с mold и кешем**. В последней строке igcc с автоматическими ccache и -pipe сравнивается с Debian GCC, у которого тоже подключён ccache. Правки создают новые входные данные, а откат и повтор из кеша возвращают уже известные. Повтор с удалёнными выходными файлами отличается от запуска Ninja без изменений.

[**Debug**](mold-amd64.json)

| Медиана, с | С нуля | Новая правка | Откат | Общий заголовок | Повтор из кеша |
| --- | ---: | ---: | ---: | ---: | ---: |
| Debian G++ 16.2.0 | 11,169 | 2,946 | 2,961 | 10,115 | 11,161 |
| Debian G++ 16.2.0 + ccache | 11,324 | 2,986 | 0,059 | 10,199 | 0,138 |
| igcc 0.5.0~exp2 + auto | 9,294 | 2,388 | 0,060 | 8,342 | 0,140 |
| Сокращение времени, % | 17,9 | 20,0 | -1,5 | 18,2 | -1,7 |

**Виртуальная машина ARM64**. Шесть проходов Release без кеша, по три задачи одновременно. В чистой сборке exp2 выиграл четыре пары из шести. Разброс от проигрыша в 17,7% до выигрыша в 16,2% не позволяет обещать ускорение на ARM. Медиана варианта до BOLT лучше, настройки ARM стоит перепроверить отдельно.

[**Release**](repeat-arm64.json)

| Медиана, с | С нуля | Новая правка | Общий заголовок |
| --- | ---: | ---: | ---: |
| Debian G++ 16.2.0 | 32,485 | 3,370 | 33,523 |
| igcc до BOLT | 28,197 | 3,417 | 30,757 |
| igcc 0.5.0~exp2 | 31,553 | 3,268 | 31,182 |
| Сокращение времени, % | 2,9 | 3,0 | 7,0 |

**Архивные замеры exp1**. Следующие две таблицы относятся к раннему пакету до [исправления обработки исключений](validation/#по-русски). Четыре прохода на компилятор.

[**Debug**](debug-arm64.json)

| Медиана, с | С нуля | Новая правка | Общий заголовок |
| --- | ---: | ---: | ---: |
| Debian G++ 16.2.0 | 44,421 | 4,342 | 38,661 |
| Исходный GNU 16.2.0, сборка с -O2 | 57,193 | 4,948 | 43,598 |
| igcc 0.5.0~exp1 | 35,605 | 3,894 | 34,929 |
| Сокращение времени, % | 19,8 | 10,3 | 9,7 |

[**Release**](release-arm64.json)

| Медиана, с | С нуля | Новая правка | Общий заголовок |
| --- | ---: | ---: | ---: |
| Debian G++ 16.2.0 | 42,874 | 3,815 | 38,762 |
| Исходный GNU 16.2.0, сборка с -O2 | 53,267 | 4,772 | 43,246 |
| igcc 0.5.0~exp1 | 44,386 | 4,097 | 42,485 |
| Сокращение времени, % | -3,5 | -7,4 | -9,6 |

Раздел Compiler generations сохраняет опыт с GCC 13–16 и двумя версиями Clang. В нём igcc ещё основан на GCC 14.2. Для текущего пакета смотри таблицы выше. В опыте с шестью входами на ARM версия до BOLT оказалась быстрее варианта с BOLT по сумме медиан. Нужны повторные замеры, чтобы выбрать настройки следующей сборки.
