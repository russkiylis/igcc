# Does less frequent garbage collection help C++ compilation?

**Six Qt Creator files took 17.65 s instead of 18.08 s with two compiler jobs.** A change to one existing GCC option saved 2.4% here. It increased peak RAM on some files and slowed one of them down. The package default stays unchanged.

GCC uses its own garbage collector (GGC) to release memory occupied by the compiler's internal structures. The change tested here affects the compiler process only. All trials use the same experimental GCC 16.2 C++ binary, without a persistent parser, PCH, unity build, cached objects or linking.

## How much to change the threshold

The measured compiler starts with a minimum heap of 262,144 KiB and a minimum expansion of 100%. We held one setting fixed and changed the other. Each row shows the median of two compilations of the Qt Creator 16.0.1 Lua plugin's `settings.cpp`. Peak RSS is the maximum for the largest individual compiler process. Collection counts and time come from separate instrumented compilations.

| Minimum heap | Expansion | Compilation | Peak RSS | Collections | Time between GC callbacks |
|---:|---:|---:|---:|---:|---:|
| 256 MiB | 100% | 19.988 s | 2,090 MiB | 3 | 1,672 ms |
| 384 MiB | 100% | 19.539 s | 2,119 MiB | 2 | 1,206 ms |
| 512 MiB | 100% | 19.758 s | 2,041 MiB | 2 | 1,500 ms |
| 640 MiB | 100% | 19.880 s | 2,227 MiB | 2 | 1,601 ms |
| 256 MiB | 140% | 19.365 s | 2,127 MiB | 2 | 1,061 ms |
| 256 MiB | 180% | 19.590 s | 2,150 MiB | 2 | 1,327 ms |

The lower peak at 512 MiB is one reason to measure the actual process. A fixed threshold alone does not predict its peak. Changing the timing of a collection can also change how much memory it recovers. On four smaller files from sdktool, the C++ lexer and the same Lua plugin neither 100% nor 140% triggered a collection. Paired changes there stayed within 0.1%.

## Holdout files

We took the 140% setting from that first test and then measured six different, unmodified Lua binding files. Each round runs both settings, alternating which goes first. The table shows whole-batch time on a single x86-64 host, including the observation harness and driver startup. CPU time is the sum across the six compilations. A plugin for counting collections runs separately. The 48 timed object files with two jobs and the 24 with one job matched the reference compiler for each input, including dependencies, exit status and diagnostic bytes.

| Jobs | Paired rounds | 100% wall | 140% wall | 100% CPU | 140% CPU |
|---:|---:|---:|---:|---:|---:|
| 1 | 2 | 29.561 s | 28.585 s | 28.977 s | 28.020 s |
| 2 | 4 | 18.080 s | 17.651 s | 29.765 s | 28.780 s |

Individual changes below are medians of paired time ratios with two jobs, which can depend on which compiles overlap. Memory numbers are maxima in MiB for the particular file across the four timed rounds. These peaks occur at different times.

| Source | Wall change | RSS 100% → 140% | Collections |
|---|---:|---:|---:|
| action | −6.64% | 614 → 671 | 1 → 0 |
| core | −0.18% | 580 → 580 | 0 → 0 |
| qt | +0.91% | 764 → 816 | 1 → 1 |
| fetch | −0.38% | 676 → 735 | 1 → 1 |
| qtcprocess | −7.61% | 644 → 679 | 1 → 0 |
| utils | −4.90% | 1,235 → 1,251 | 2 → 1 |

## Reproduce

The first three commands verify the stored evidence offline. The optional archive check needs the original Qt Creator tarball. The remaining commands use the experimental compiler from the private Debian 13 build. The tools use real object compilations and require the matching compiler plugin headers.

```sh
cd next/experiments/heap
python3 -B test_heap.py
python3 -B verify_heap.py
python3 -B verify_heap.py --creator "$CREATOR"
python3 -B pressure.py "$CREATOR" "$CXX" first.json.gz
python3 -B pressure.py "$CREATOR" "$CXX" ordinary.json.gz --cases main addkitoperation lexer messagemanager --rounds 4 --policies base grow140
python3 -B family.py "$CREATOR" "$CXX" serial.json.gz --cases action core qt fetch qtcprocess utils --jobs 1 --rounds 2
python3 -B family.py "$CREATOR" "$CXX" parallel.json.gz --cases action core qt fetch qtcprocess utils --jobs 2 --rounds 4
```

For an independent manual test, run `ig++ -Q --help=params -x c++ -c /dev/null -o /dev/null | grep ggc-min`. Compare an ordinary compilation with the same command plus `--param=ggc-min-expand=140`. Keep that option out of a launcher comparison. Explicit compiler parameters can force the ordinary path, and debug objects can record different compiler switches.

## По-русски

**Ускорение на шести файлах Qt Creator составило 3,3% при одной компиляции за раз и 2,4% с двумя потоками.** Изменили порог, при котором GCC проверяет, какие внутренние структуры можно удалить. В памяти остаётся больше данных до следующей очистки. На `qtcprocess.cpp` это позволило целиком пропустить один проход. На `qt.cpp` проход остался, память выросла и компиляция даже немного замедлилась.

На тяжёлом `settings.cpp` выбрали 140% по результатам короткого опыта с шестью вариантами. Затем проверили этот вариант на шести других исходниках. В четырёх небольших примерах сборщик вообще не запускался. Команды выше воспроизводят опыт. Если проверяешь на своём проекте, сравни реальные затраты памяти с рабочим числом параллельных сборок. Общую настройку igcc мы сохранили. Все измерения относятся к компиляции отдельных объектов без линковки и без сохранённого разбора заголовков.
