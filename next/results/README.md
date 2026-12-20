# GCC 16.2 measurements

## Installed igcc 0.5.0~exp1 on Ryzen

[Raw observations](debug-amd64.json) · [How to build](../BUILD.md) · [Compiler changes](../PORTING.md)

**16.0% less time for a clean Debug build** compared to Debian GCC 16.2.0, a 1.19× speedup. One source edit took 15.8% less time, a shared header edit 16.1% less. All 12 paired runs favored igcc. The elapsed time reduction in each pair ranged from 15.4% to 16.4%. The fixture has 18 object files, including moc output. This is a small CMake project, independent of the older 8,691-command Qt build.

![Qt 5.15 elapsed time for GCC 16, igcc and Clang](debug-en.svg)

| Debug, median seconds | Clean | One source | Public header |
|---|---:|---:|---:|
| Debian G++ 16.2.0 | 11.488 | 3.177 | 10.375 |
| GNU G++ 16.2.0 built locally with G++ 14 at -O2 | 14.661 | 4.115 | 13.259 |
| igcc 0.5.0~exp1 based on GNU 16.2.0 | **9.648** | **2.676** | **8.707** |
| Clang 23.1.8 | 16.828 | 4.647 | 14.802 |

The Debian build is a stronger baseline than the locally built original. Both are useful. One measures the benefit over an existing distribution compiler, the other controls GNU source and configure options. The Clang trial keeps its default GCC header discovery. All use a shared GCC 16 runtime, the same GNU linker, Ninja with six jobs and the same workload. CMake configuration is outside the timer. No PCH, unity, object cache or automatic pipe. The order is reversed for each pair of rounds. Every program ran and its output matched after every change.

[Release, same fixture and procedure](release-amd64.json). Elapsed time fell **12.7%** for a clean build compared to Debian G++ 16.2.0. All 12 pairs also favored igcc here.

| Release, median seconds | Clean | One source | Public header |
|---|---:|---:|---:|
| Debian G++ 16.2.0 | 9.481 | 2.571 | 8.487 |
| GNU G++ 16.2.0 built locally with G++ 14 at -O2 | 12.452 | 3.439 | 11.144 |
| igcc 0.5.0~exp1 based on GNU 16.2.0 | **8.277** | **2.254** | **7.424** |
| Clang 23.1.8 | 16.500 | 4.533 | 14.481 |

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

The first comparison requires Debian 13 amd64, system GCC 14.2, Clang 19, the original 0.4.1~exp6 package and the dependencies of [the build-and-edit tests](../../bench/edit/). [The manifest](../tools/versions-amd64.json) pins the additional Debian and LLVM packages. The extractor unpacks them without installing them or changing system repositories. Set `UPSTREAM` to the directory with the unpacked Debian benchmark sources.

```sh
python3 -B next/tools/extract.py --into "$PWD/build/comparison"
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

![Время сборок GCC 16, igcc и Clang](debug-ru.svg)

На Ryzen готовый пакет собрал небольшой проект Qt 5.15 в режиме Debug за 9,648 с против 11,488 с у Debian GCC 16.2. Это ускорение в 1,19 раза. Правка одного исходника заняла 2,676 с против 3,177 с. Правка общего заголовка вызвала пересборку 16 объектов за 8,707 с против 10,375 с. Линковка входит во время. Выполнение проверяется отдельно. Показаны медианы четырёх проходов. Кеш, PCH и unity отключены.

Для Release условия те же. С нуля получилось 8,277 с против 9,481 с у готового GCC 16.2 из Debian. Это экономия 12,7% времени. Для проверки оптимизаций компилятора отдельно показана исходная сборка GNU через G++ 14. Она заметно медленнее версии из Debian, поэтому для основной цифры взят готовый дистрибутивный компилятор.

Раздел Compiler generations сравнивает поколения компиляторов на одном небольшом проекте. В строке igcc стоит экспериментальная сборка на GCC 14. На этой задаче новый обычный GCC 16 уже сокращает время чистой сборки относительно GCC 14 примерно на 14%. Общее время большого рабочего проекта из этих цифр вывести нельзя.

Раздел What optimizing the compiler alone buys показывает эффект оптимизации программ самого компилятора. У всех трёх вариантов одни и те же исходники GCC 16.2. По сумме медиан выигрыш составил 29,5% относительно нашей сборки обычным G++ 14 с `-O2`. Основной эффект уже есть до BOLT. Все пять сгенерированных объектов совпали. В шестой задаче измерялся только разбор исходника QCustomPlot. В повторном опыте с шестью группами изменений сумма медиан снизилась ещё на 6,0% с 9,115 до 8,572 с. Главный вклад дал разбор исходника QCustomPlot. Оценивать эффект для пользователя лучше по сравнению с готовым GCC 16 из Debian.
