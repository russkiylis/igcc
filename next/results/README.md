# Establishing the GCC 16 baseline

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

## Reproduce

Verify the stored samples offline from the repository root.

```sh
python3 -B next/tools/extract.py
python3 -B next/tools/compare.py next/results/first-amd64.json
python3 -B next/tools/screen.py next/results/control-amd64.json
```

The first comparison requires Debian 13 amd64, system GCC 14.2, Clang 19, the original 0.4.1~exp6 package and the dependencies of [the build-and-edit tests](../../bench/edit/). [The manifest](../tools/versions-amd64.json) pins the additional Debian and LLVM packages. The extractor unpacks them without installing them or changing system repositories. Set `UPSTREAM` to the directory with the unpacked Debian benchmark sources.

```sh
python3 -B next/tools/extract.py --into "$PWD/build/comparison"
python3 -B next/tools/compare.py build/new.json --run "$PWD/build/comparison"
```

To measure the second table, build the unmodified source variant using the [build instructions](../BUILD.md). Set `work` to its build directory.

```sh
p="$work/vanilla-stage/usr/lib/igcc/toolchains/16"
python3 -B next/tools/screen.py build/host-comparison.json --root "$p" --compiler \
  plain="$p/libexec/gcc/$(gcc -dumpmachine)/16" \
  thin="$work/tuned/optimized/gcc" bolt="$work/tuned/bolt/final"
```

## Как читать эти результаты

Верхняя таблица сравнивает поколения компиляторов на одном небольшом проекте. В строке igcc стоит экспериментальная сборка на GCC 14. На этой задаче новый обычный GCC 16 уже сокращает время чистой сборки относительно GCC 14 примерно на 14%. Общее время большого рабочего проекта из этих цифр вывести нельзя.

Вторая таблица показывает эффект оптимизации программ самого компилятора. У всех трёх вариантов одни и те же исходники GCC 16.2. По сумме медиан выигрыш составил 29,5% относительно нашей сборки обычным G++ 14 с `-O2`. Основной эффект уже есть до BOLT. Все пять сгенерированных объектов совпали. В шестой задаче измерялся только разбор исходника QCustomPlot. Для оценки готового пакета нужно отдельно сравнивать его с поставляемым в Debian GCC 16.
