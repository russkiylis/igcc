# Skipping canonicalization of missing system headers

**The trial reduced median compile time by 0.99% on Debian x86-64** in a
36-pair, single-executable test of nine Qt Creator files. All 36 comparisons
favored the new path. The images use GCC 16.2 with [foldreuse](../foldreuse/).
The timed workloads use neither PCH nor an object cache. A separately
linked compiler needs its own measurement. [По-русски](#по-русски)

## What changes

Finding a header can involve many failed searches. GCC asks `lrealpath`
to resolve each candidate system-header path before opening it. The
preprocessor keeps the resulting spelling only when it is strictly shorter.
When resolution fails, `lrealpath` returns a copy of the original name,
which the length comparison then discards.

[The filter](filter.inc) asks `stat` first, only where GCC would already
consider shortening a path. If `stat` reports `ENOENT`, the spelling stays
unchanged. A successful probe and every other error go through GCC's
usual resolver. Precompiled-header checks, the existing table of failed
lookups, file opening and diagnostics keep their original order.

The decision lasts for one lookup. The filter adds no cache. Files and
links must remain stable during compilation. The probe and later open
cannot give an atomic snapshot. A process that changes the include tree
concurrently or a filesystem with inconsistent lookup behavior can
invalidate the assumption. The audit mode checks each skipped candidate
against the original shortening function.

## Measurements on Debian x86-64

Each pair used the same optimized executable. Side A selected ordinary
GCC path shortening. Side B enabled the probe in A/B and repeated the
original lookup in A/A. The table gives B time divided by A time.
AB and BA show the medians by execution order. Values below one favor
side B. The full [Qt workload](../qtscreen/) used four rounds.
The [A/B comparison](linux-ab.json) used seed 162271 with a median
control elapsed time of 1,338.58 ms. The [A/A control](linux-aa.json)
used seed 162276 with both sides on the original lookup. Both reports
have the same executable, input and output hashes.

| Measure | Median | B faster | AB | BA | Median block | Block range |
|---|---:|---:|---:|---:|---:|---:|
| A/B elapsed | 0.990079 | 36/36 | 0.990119 | 0.990028 | 0.992298 | 0.991839–0.992757 |
| A/B CPU | 0.990073 | 36/36 | 0.990083 | 0.990063 | 0.992300 | 0.991846–0.992754 |
| A/A elapsed | 1.000030 | 18/36 | 1.000319 | 0.999640 | 1.000218 | 0.999806–1.000630 |
| A/A CPU | 0.999967 | 19/36 | 1.000302 | 0.999651 | 1.000224 | 0.999812–1.000635 |

The six heavier files had an elapsed median of 0.991561 with 24 wins
in 24 comparisons. Taking the median CPU time saved per file gave a
range of **12.223 to 14.204 ms** across the nine inputs. That similar
absolute saving corresponded to a 0.25% median CPU reduction on
`node` and 1.37% on `state`. This is a compiler-process result.
It does not measure linking, parallel project builds or incremental
rebuilds.

## Why the host matters

The filter adds a metadata query on existing paths. Its cost and the
savings on missing paths depend on the host library, the filesystem
and the length of the include search.

* Debian 13 uses [glibc 2.41](https://packages.debian.org/trixie/libc6).
  Its [resolver](https://raw.githubusercontent.com/bminor/glibc/release/2.41/master/stdlib/canonicalize.c)
  tries `readlink` on path components. On failure a caller-provided
  buffer may contain a prefix, but the return value used by GCC is null.
* [Apple's resolver](https://raw.githubusercontent.com/apple-oss-distributions/Libc/main/stdlib/FreeBSD/realpath.c)
  uses `getattrlist` with a fallback to `lstat`. A legacy Darwin ABI can
  accept a missing final component. The generator enables the probe on
  Linux with glibc and Darwin with `__DARWIN_UNIX03` enabled. Other
  environments keep GCC's original path.
* The cross compiler running on a Mac still uses the Mac filesystem,
  even when emitting Linux x86-64 code. Its eleven system directories
  had 11 to 21 path components. The same benchmark with `--sysroot /`
  uses 2 to 12 without an additional private header override. The
  difference is nine extra components before each Mac search directory.

## Mac measurements

In the Mac counting run **12,400 of 16,812 paths** were absent. A
separate probe measured 1.866 seconds resolving the missing paths and
0.170 seconds spent on the additional probes across all candidates.
These are cumulative measurements across nine files under variable load.

| Switched comparison | Seed | Median elapsed | Median CPU | CPU wins |
|---|---:|---:|---:|---:|
| Initial prototype, three files | 162270 | 0.928127 | 0.934877 | 11/12 |
| Full compilation, nine files | 162271 | 0.953155 | 0.958821 | 28/36 |
| Preprocessing only with `-E` | 162273 | 0.801181 | 0.800349 | 36/36 |
| Preprocessing control on both sides | 162274 | 1.000374 | 0.993955 | 20/36 |

For the full compilation the CPU medians were 0.957902 for AB and
0.958821 for BA. CPU block ratios ranged from 0.963809 to 0.982914.
Eight of nine inputs improved by their own median CPU ratio. One
measured 1.004642 even though its preprocessing ratio was 0.805646.
The preprocessing CPU medians across files ranged from 0.741654 to
0.843152, versus 0.934742 to 1.042346 with both sides on the control.
Preprocessing is one phase of compilation. Its percentage cannot be
applied to the whole build. The high background load also limits how
precisely these Mac results predict a second run.

## Compatibility checks

The audit replays the original shortening function on each skipped
candidate and aborts if it would choose a shorter spelling. Counts mode
also reports the total number of probes and misses, without paths.
Both Mac images reproduced the nine measured files' assembly,
dependencies and diagnostics.

[Seventeen focused cases](check_paths.py) matched between the two
positions of the switched executable on Debian x86-64. On Mac they
also matched across base, lean, audit and counts. Fourteen compiled
and three produced the expected errors. Cases include

* A symlink redirected between hard links to the same header. Each
  directory has a different neighboring header, so the search path
  affects the program even though the header inode stays the same.
* A longer target name, dangling and cyclic links, insufficient
  permissions, a directory shadowing a file and a non-directory in a
  path. The suite also exercises `#include_next`, `__has_include`,
  ordinary user directories and `-fno-canonical-system-headers`.
* A valid `.gch` file or directory with the source header absent.
  Each image writes its own compatible PCH before the check. An early
  return from the entire search on `ENOENT` would break these cases.

The legacy Darwin guard was tightened after timing. The filter body
after preprocessing was checked byte for byte on the Linux/glibc and
modern Darwin configurations. The guard change affects only unsupported
Darwin configurations.

## Reproduce on the Linux research workspace

Use an ordinary account in the [optimized GCC 16.2 workspace](../foldreuse/).
The build needs the sibling [foldreuse](../foldreuse/) and
[seen](../seen/) generators. `WORK` holds `src-igcc` and
`native/optimized`. Set `QML` to the pinned Qt source directory and
`OUT` to a fresh directory outside those trees. Each mode creates its
own `libcpp.a` with just `files.o` replaced. The build checks archive
order and every member before linking.

```bash
D=next/experiments/pathmiss
Q=next/experiments/qtscreen
bash -n "$D/build"
python3 -B -Werror -m unittest discover -s "$D" -p 'test_*.py'
JOBS=2 bash "$D/build" "$WORK" "$OUT/paired" paired
python3 -B "$Q/run.py" "$OUT/paired/cc1plus" "$OUT/ab" --source "$QML" \
  --switch pathmiss --group all --rounds 4 --seed 162271
python3 -B "$Q/run.py" "$OUT/paired/cc1plus" "$OUT/aa" --source "$QML" \
  --switch pathmiss --negative --group all --rounds 4 --seed 162276
python3 -B "$D/check_paths.py" --paired "$OUT/paired/cc1plus" > "$OUT/paths-paired.json"
for mode in base lean audit counts; do
  JOBS=2 bash "$D/build" "$WORK" "$OUT/$mode" "$mode"
done
python3 -B "$Q/run.py" "$OUT/base/cc1plus" "$OUT/direct" --source "$QML" \
  --trial "$OUT/lean/cc1plus" --group all --rounds 4 --seed 162272
python3 -B "$D/check_paths.py" "$OUT"/{base,lean}/cc1plus \
  --paired "$OUT/paired/cc1plus" --audit "$OUT/audit/cc1plus" \
  --counts "$OUT/counts/cc1plus" > "$OUT/paths.json"
```

[Preprocessing alone](preprocess.py) adds `-E` and compares output,
diagnostics and dependencies. A negative control runs the original
path on both sides. The final command disables canonicalization before
the tested code can run. Pass `--private` and `--sysroot` consistently
to both timing scripts if the headers live outside the usual directories.

```bash
python3 -B "$D/preprocess.py" "$OUT/paired/cc1plus" "$OUT/pre.json" \
  --source "$QML" --seed 162273
python3 -B "$D/preprocess.py" "$OUT/paired/cc1plus" "$OUT/pre-aa.json" \
  --source "$QML" --seed 162274 --negative
python3 -B "$D/preprocess.py" "$OUT/paired/cc1plus" "$OUT/pre-disabled.json" \
  --source "$QML" --seed 162275 --uncanonical
```

## По-русски

**На Debian x86-64 медиана времени компиляции уменьшилась на 0,99%.**
Пробная ветка выиграла все 36 сравнений на девяти файлах Qt Creator.
Оба варианта запускались внутри одного компилятора. Отдельно собранные
бинарники нужно проверять своим замером.

В [сравнении A/B](linux-ab.json) медианная экономия процессорного времени
для каждого файла составила от **12,223 до 14,204 мс**. На тяжёлом
`node` разница в процентах составила 0,25%, а на `state` уже 1,37%.
В [контрольном прогоне A/A](linux-aa.json) оба раза работала исходная
ветка. Соотношение времени составило 1,000030 по часам и 0,999967 по
затратам процессора. Хеши компилятора, входов и результатов совпали
между двумя прогонами.

GCC перебирает несколько каталогов в поисках каждого системного
заголовка. Даже для отсутствующих файлов он пытается развернуть
символические ссылки и сократить путь. Пробная версия сначала вызывает
`stat`. Только при `ENOENT` она сохраняет исходное имя. Проверка `.gch`,
открытие файла, диагностика и обычный поиск по каталогам сохраняются.
Между поисками компилятор ничего не запоминает.

На Mac отсутствовали 12 400 из 16 812 кандидатов. Здесь пути были на
девять компонентов длиннее, а системная библиотека проверяла их иначе.
На этапе препроцессора медиана времени сократилась примерно на 20%,
на полной компиляции этих файлов на 4,68%. У одного файла препроцессор
сэкономил около 19% процессорного времени, а полная компиляция заняла
на 0,46% больше процессорного времени. Параллельно менялась нагрузка.
Переносить результат на весь проект или другую машину нельзя.

На Debian x86-64 и Mac совпали все 17 специальных проверок в одном
бинарнике при переключении веток. На Mac проверили ещё и четыре
отдельные сборки. Среди случаев были замена символической ссылки при
неизменном inode, недостаток прав и чтение PCH без исходного заголовка.
В замерах скорости PCH и кеш объектов не применялись.
У приёма есть цена. Для существующего файла появляется дополнительный
запрос метаданных. Если промахов мало, выигрыш может исчезнуть. Во время
одной компиляции дерево заголовков должно оставаться стабильным.
