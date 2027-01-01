# A short path for small GCC allocations

**The first native test of nine Qt Creator sources took 0.74% less time
through assembly.** All 36 paired compilations were faster at `-O2 -g0`.
Both compilers used the same [lean folding change](../../foldreuse/).
In the full 47-object Qt build at `-O0 -g`, the candidate took 0.33%
longer. At `-O2 -g` it took about 0.39% less time with virtually unchanged
CPU consumption. The experiment stays outside the pilot package.
[По-русски](#по-русски)

## What changed

The page allocator usually has a hint for its next free slot. The original
function also handles new pages, bitmap scans, finalizers and statistics.
The [short path](slot.inc) accepts requests below 512 bytes with no finalizer
and requires a page with **at least two** free slots. It checks the hint's
bit, marks it, advances the hint, decrements the remaining count and adds
the rounded allocation size to both GCC memory counters. A full page may
need to move within the list. Taking its last slot always uses GCC's
original path. So do occupied hints and the sentinel after the final slot.

In a separate count over four Qt Creator files on macOS, 12,530,851 of
15,104,543 allocations passed all the guards. Of 7,056,518 cleared
allocations, the five most common requests were 40, 32, 168, 48 and 24
bytes. The trial clears those exact sizes with constant-size calls. Other
sizes use the requested byte count unchanged. No zeroed page is assumed.
Memory is neither reserved for future commands nor shared between them.

| Mode | Raw allocation | Cleared allocation |
| --- | --- | --- |
| `base` | Original | Original |
| `slot` | Short path if eligible | Original wrapper calls the allocator |
| `plain` | Short path if eligible | Same path, variable-size memset |
| `trial` | Short path if eligible | Same path, five common sizes specialized |
| `grouped` | Short path if eligible | Overlapping fixed-length stores within the requested range |

Detailed allocation statistics, GC poisoning, always-collect builds,
Valgrind checking, Valgrind annotations and allocation tracing at level
three or above all disable the short path. The GC checking flags are
compile-time options. The runtime option `-fchecking=2` is a separate test.

## Measurements

The first Debian amd64 run used the original [qtscreen](../../qtscreen/)
workload, seed 162064 and four rounds. Candidate/control below one is
better. AB starts with the control and BA starts with the candidate.

| Native `trial` / `base` | Median | AB | BA | Block median | Block range |
| --- | ---: | ---: | ---: | ---: | ---: |
| Wall | 0.992618 | 0.992618 | 0.992766 | 0.993127 | 0.992889–0.993364 |
| CPU | 0.992613 | 0.992613 | 0.992792 | 0.993080 | 0.992770–0.993389 |

The control median was 1339.34 ms wall and 1338.83 ms CPU. Each launch
read one source and wrote assembly and dependencies. Checks compare both
outputs and diagnostics. No PCH, reused object or link step was involved.
A change of executable layout can affect results from separately linked
images. This workload measures one component only.

We then ran `plain` with seed 162065. This keeps the same allocation
branches and clears every allocation using a run-time size.

| Native `plain` / `base` | Median | AB | BA | Block median | Block range |
| --- | ---: | ---: | ---: | ---: | ---: |
| Wall | 0.998378 | 0.998704 | 0.998176 | 0.998348 | 0.998057–0.998638 |
| CPU | 0.998387 | 0.998686 | 0.998287 | 0.998354 | 0.998054–0.998653 |

The control median was 1337.29 ms wall and 1336.73 ms CPU. The candidate
won 32/36 elapsed-time pairs and 33/36 CPU pairs. The **0.16%** elapsed
reduction in this run is smaller than the **0.74%** with the five
specialized clears. The gap is 0.58 percentage points. The two tests
used different schedules and separate binaries. A direct comparison
between the two candidates would be needed to isolate that effect.

An [arm64 macOS run](measurements/mac.json) used six rounds and seed 162104.
The median wall ratio was 0.970898 across 54 pairs. Balanced blocks ranged
from 0.945932 to 1.249866. Running [the same compiler on both sides](measurements/mac-control.json)
yielded 0.986671 with blocks from 0.969848 to 1.031427. This shared host
was too noisy to quantify a small speed gain. Both reports contain input
and output hashes and the individual wall and CPU samples.

### Full Qt library and compiler checks

The native `trial` passed all 16 language modes, 48 links, 32 diagnostic
comparisons and both CMake checks. The five stress cases also matched,
with 22 collections per compiler and matching final heap rows.

The same private drivers built all 47 objects, the archive and a linked
probe at `-O0 -g -j6`. The two build orders showed a small loss. The
candidate took **0.33% longer** in wall time and 0.13% more CPU. Both the
flags and the amount of work differ from the nine-source screen. Two
pairs are insufficient to establish a regression of this size.

| Order | Control (s) | Trial (s) |
| --- | ---: | ---: |
| AB | 11.688850391 | 11.726745661 |
| BA | 11.691277032 | 11.730340255 |

At `-O2 -g -j6` both orders favoured the candidate, with different
margins. The median control/trial ratio was 1.003923 for elapsed time and
0.999774 for CPU, close to a tie. Across the two optimization levels
there is no consistent improvement in full builds. **Keep this variant
out of the default compiler.**

| Order | Control (s) | Trial (s) |
| --- | ---: | ---: |
| AB | 15.002603940 | 14.902555950 |
| BA | 14.946796134 | 14.929889228 |

## Reproduce

Use a private amd64 [pilot worktree](../README.md) with the exp2 PGO build,
the same Qt inputs as the pilot and a fresh private directory `run`.
Use absolute paths. Run these commands from this directory. Start with
timings. Each trial is an independent private build. No installation
or changes under the original GCC source directory are needed.

```sh
for mode in base trial plain
do
  JOBS=2 bash build "$work" "$run/$mode" "$mode" || exit 1
done
for mode in trial plain
do
  seed=162064
  if test "$mode" = plain
  then
    seed=162065
  fi
  python3 -B ../../qtscreen/run.py "$run/base/cc1plus" "$run/time-$mode" \
    --trial "$run/$mode/cc1plus" --source "$source" --private "$private" \
    --group all --rounds 4 --seed "$seed" || exit 1
done
```

The checks below use a stand-alone C++14 test program, heavy C++ template
instantiations, the pilot language and diagnostics tests, then the full Qt
library. The sanitizer run requires the host C++ sanitizer runtime.

```sh
python3 -B test_slots.py --root "$work/src-igcc"
python3 -B test_slots.py --root "$work/src-igcc" --sanitize
python3 -B stress.py "$run/base/cc1plus" "$run/trial/cc1plus" "$run/stress.json"
python3 -B check.py "$work" "$run/base" "$run/trial" "$run/smoke"
python3 -B check.py "$work" "$run/base" "$run/trial" "$run/qt" \
  --qt "$source" "$private" "$autogen" --jobs 6 --pairs 2
python3 -B check.py "$work" "$run/base" "$run/trial" "$run/qt-o2" \
  --qt "$source" "$private" "$autogen" --jobs 6 --pairs 2 --opt 2
```

The [model](model.cc) checked 1,103,232 combinations, 31,878 successful
allocations and 98,352 clear ranges. The generator produced all five source
pairs. The model checks page metadata, bitmap words, counters, return
addresses, and bytes before and after the requested clear range.

[Stress](measurements/stress.json) exercised five matched flag sets on
macOS, including DWARF 4, DWARF 5, `-g3`, `-fchecking=2` and generation of
UBSan instrumentation. [An extra run](measurements/checking.json) compiled
the affected units with `ENABLE_GC_CHECKING` to exercise the fallback.
Both runs matched assembly and dependencies in all five cases. In each
instrumented run, both compilers collected 24 times and reported the same
final heap rows. Intermediate GC counts can vary between runs. The harness
compares assembly under identical flags because GCC records
`-fmem-report` in the DWARF producer string.

## По-русски

В девяти файлах Qt Creator на Debian amd64 время компиляции до ассемблера
сократилось на **0,74%** при `-O2 -g0`. Выиграли все 36 пар. При
обнулении переменного размера выигрыш составил **0,16%** в 32 из 36 пар
по времени и в 33 из 36 по CPU. Измерения шли в разном порядке и на
отдельно слинкованных образах. Чтобы отделить эффект пяти частых размеров,
нужно напрямую сравнить `plain` и `trial`. На Mac разброс при повторных
замерах оказался слишком большим для уверенной оценки.

В полной сборке 47 объектов с `-O0 -g -j6` вариант оказался медленнее
на 0,33% по времени и на 0,13% по CPU. При `-O2 -g -j6` вышло на 0,39%
быстрее при практически том же потреблении CPU. На каждый режим есть
по две пары. Устойчивого выигрыша в полной сборке пока нет, оставляем
оптимизацию выключенной. Повлиять
могли и флаги, и состав файлов, и параллелизм. На Debian
прошли 16 режимов C++, 48 линковок, 32 проверки диагностики, обе проверки
CMake и пять нагрузочных проверок. Оба образа выполнили по 22 сборки мусора.

GCC уже хранит подсказку о следующем свободном месте на странице. Мы
проверяем её и при успехе выделяем место сразу. Новые страницы, занятые
ячейки, последний свободный слот, финализаторы, отладочные режимы и
подробная статистика остаются на штатном пути. В `trial` для пяти частых
размеров число обнуляемых байтов заранее известно компилятору. Размер
выделения и границы записи сохраняются. На мусор в памяти мы не надеемся.

Команды выше сначала сравнивают скорость, затем проверяют работу с памятью,
сборку шаблонов, диагностику и библиотеку Qt. Все варианты используют
одинаковое изменение в `cp-gimplify.cc`. PCH и кеш готовых объектов не
применяются. В замерах девяти файлов шаг линковки пропущен, а в полной
проверке библиотеки он включён.
