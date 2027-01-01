# Does less frequent garbage collection help C++ compilation?

**All 14 Qt Creator Lua bindings compiled in 22.77 s instead of 25.07 s with 12 jobs.** Allowing GCC to collect memory later saved 9.2% of this batch. In a separate pass, sampled peak anonymous memory of the compilers increased by about 496 MiB. See the [trade-off](#raising-the-minimum-heap-for-heavy-c-files) before testing it. The package default stays unchanged.

GCC uses its own garbage collector (GGC) to release memory occupied by the compiler's internal structures. The change tested here affects the compiler process only. All trials use the same experimental GCC 16.2 C++ binary, without a persistent parser, PCH, unity build, cached objects or linking.

**[A native GCC trial](defer/) makes the decision at collection time.** On the same 14 inputs, with a different pair of GCC images, the trial saved 10.05% with 12 jobs. It also checked available memory and respected explicit flags. Compare times only within each experiment.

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

## Raising the minimum heap for heavy C++ files

On an AMD Ryzen 5 3600 we tested a second option using the GCC 16.2 toolchain installed by igcc exp2. The same 14 Lua bindings from Qt Creator 16.0.1 were split into eight initial files and six others. With four jobs and no object cache the initial batch fell from **22.48 to 20.07 seconds** at a minimum of 1,536 MiB. On the six remaining files, 768 MiB was already enough. The two rounds run in opposite orders.

| Source set | Minimum, MiB | Wall, s | CPU, s | Largest process, MiB | Collections in a separate run |
|---|---:|---:|---:|---:|---:|
| Initial 8 | 256 | 22.481 | 56.089 | 2,090 | — |
| Initial 8 | 768 | 21.260 | 52.512 | 2,322 | — |
| Initial 8 | 1,536 | 20.072 | 51.346 | 2,517 | — |
| Remaining 6 | 256 | 14.536 | 37.480 | 1,421 | 5 |
| Remaining 6 | 768 | 13.465 | 35.005 | 1,697 | 0 |
| Remaining 6 | 1,536 | 13.545 | 34.977 | 1,697 | 0 |

The six-file control spent 2.132 s between the GC callbacks. Raising the minimum avoided those collections. It did not help all files. For instance, `translate.cpp` used 1.91 s of CPU in the control and 1.98 s with the largest minimum. Low-cost files like this had no collections in the first place. The largest process grew by 276 MiB on this set. The peak for the initial set rose by 427 MiB. These per-process maxima do not measure simultaneous use by the build.

The command-line option `--param=ggc-min-heapsize=786432` sets a minimum **in KiB**. This is a threshold in GCC's garbage collector. It neither reserves 768 MiB in advance nor limits the compiler's total resident memory. At the 100% expansion setting, the initial normal collection check can be delayed until about twice that size. Keep memory for other jobs and compare the exact same files before making this change. The package default has not changed.

### How much memory was live at once?

| All 14 files, 12 jobs | Wall, s | CPU, s | Largest process, MiB | Sampled anonymous RSS, GiB |
|---|---:|---:|---:|---:|
| GCC in exp2, 256 MiB | 25.065 | 125.116 | 2,090 | 5.754 |
| 1,536 MiB | 22.769 | 116.189 | 2,517 | 6.238 |

The complete batch saved 2.30 s (9.2%). In another, untimed pass we ran GCC with a [wrapper](capacity.py) reading only the `cc1plus` children it started. Their aggregate anonymous resident memory rose by about **496 MiB** at the sampled peak. The estimate holds each sample until the next one, approximately every 20 ms. This figure excludes file-backed mappings, assemblers and other processes, and can miss short peaks. The ordinary timings above have no sampler or compiler plugin.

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

For the additional runs from the same checkout and with a new report path per command

~~~sh
python3 -B test_capacity.py
python3 -B check_headroom.py
first="settings utils action qtcprocess qt fetch core messagemanager"
rest="gui hook install macro texteditor translate"
python3 -B headroom.py "$CREATOR" first.json --jobs 4 --rounds 2 \
  --cases $first --policies base heap768 heap1536
python3 -B headroom.py "$CREATOR" rest.json --jobs 4 --rounds 2 \
  --cases $rest --policies base heap768 heap1536 --observe
python3 -B headroom.py "$CREATOR" all.json --jobs 12 --rounds 2 \
  --cases $first $rest --policies base heap1536 --capacity
~~~

The [initial](headroom-1.json), [other](headroom-2.json) and [parallel](headroom-3.json) rows hold wall and CPU time in ns, maximum resident set in KiB, minor and major faults. The optional `probe` rows report collections, time in collections in ns, function count and observed span in ns. The `sampled` pair reports anonymous KiB and sample count. The script checks object and dependency bytes, exit status and diagnostics before saving the numbers.

## По-русски

В [отдельном опыте внутри GCC](defer/#по-русски) сам компилятор решал, можно ли отложить очистку. В двух парных замерах на 14 файлах он сэкономил 10,05% времени при 12 заданиях. Для этого опыта собрали отдельную пару компиляторов. Сравнивать время между разными сериями напрямую нельзя.

### Чистая компиляция тяжёлых файлов

В отдельном опыте с четырьмя задачами изменили нижний порог памяти для сборщика мусора GCC. На восьми файлах из Qt Creator время снизилось с **22,48 до 20,07 с** при пороге 1 536 МиБ. Самый тяжёлый процесс вырос с 2 090 до 2 517 МиБ. На шести других файлах порога в 768 МиБ уже хватило. Время сократилось с 14,54 до 13,47 с, пик процесса вырос с 1 421 до 1 697 МиБ. Отдельный прогон со счётчиками показал пять очисток за 2,13 с на штатной настройке и ни одной с увеличенным порогом. Время каждой группы измеряли дважды в противоположном порядке, без кеша объектов и линковки.

Параметр `--param=ggc-min-heapsize=786432` задаёт 768 МиБ **в кибибайтах**. Он влияет на то, когда GCC проверяет память. У процесса нет ограничения в 768 МиБ, и эта память не выделяется заранее. На части исходников очисток не было и до этого. Чем больше одновременных задач, тем важнее проверить расход памяти на своей машине перед постоянным применением. Настройку по умолчанию в пакете оставили прежней.

Когда запустили все 14 файлов при `-j12`, получилось **25,07 с против 22,77 с**, экономия 9,2%. В отдельном прогоне опрашивали счётчики анонимной резидентной памяти запущенных `cc1plus` примерно каждые 20 мс. Наибольшая измеренная сумма выросла с 5,75 до 6,24 ГиБ, то есть примерно на 496 МиБ. В это число не входят файлы, отображённые в память, ассемблер и другие процессы. Короткие пики между замерами могли пропасть. При штатном измерении времени этот опрос был отключён.

### Предыдущий опыт с коэффициентом роста

**Ускорение на шести файлах Qt Creator составило 3,3% при одной компиляции за раз и 2,4% с двумя потоками.** Изменили порог, при котором GCC проверяет, какие внутренние структуры можно удалить. В памяти остаётся больше данных до следующей очистки. На `qtcprocess.cpp` это позволило целиком пропустить один проход. На `qt.cpp` проход остался, память выросла и компиляция даже немного замедлилась.

На тяжёлом `settings.cpp` выбрали 140% по результатам короткого опыта с шестью вариантами. Затем проверили этот вариант на шести других исходниках. В четырёх небольших примерах сборщик вообще не запускался. Команды выше воспроизводят опыт. Если проверяешь на своём проекте, сравни реальные затраты памяти с рабочим числом параллельных сборок. Общую настройку igcc мы сохранили. Все измерения относятся к компиляции отдельных объектов без линковки и без сохранённого разбора заголовков.
