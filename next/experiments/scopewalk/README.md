# Scope traversal in GCC 16.2

**We retained the existing code.** GCC looked for an enclosing class
434,061 times in nine Qt Creator files. It examined 826,894 scope levels,
about 1.91 per exit. The measured region, including instrumentation,
accounted for only 0.056–0.064% of frontend elapsed time. The second idea,
avoiding reversal of a template-parameter list around namespace changes,
encountered no list longer than one element.

## Evidence

The [x86-64 profile](../../review/qt6-profile-ryzen.json.gz) had no samples
named `leave_scope`, `resume_scope`, `pop_namespace`, `push_inner_scope`,
`push_inner_scope_r` or `pop_inner_scope` among 19,745 observations.
Inlining can hide these functions, so a separate instrumented GCC counted
their actual work on the [nine Qt inputs](../qtscreen/manifest.json).

| Probe run | Total elapsed | Class exit region | Namespace entry and exit |
|---|---:|---:|---:|
| [First](mac.json) | 21.190 s | 11.860 ms | 9 µs |
| [Repeat](repeat.json) | 15.118 s | 9.681 ms | 11 µs |

Both runs used macOS arm64 executables targeting Linux x86-64 with
GNU C++20, `-O2 -g0 -fPIC`, no PCH and no result cache. The first
collected all nine probes before checking controls. The repeat used
the runner below, pairing a probe and a control for each input. Assembly,
dependency files and diagnostics after stripping counter records matched
for each input. Counts were identical in both runs. Elapsed times varied.

- The class probe surrounds the class-specific part of `leave_scope`,
  including the loop resetting `class_binding_level`. Of the 434,061
  exits, 241,950 visited one level and 379,870 found no enclosing class.
  The maximum depth was 20. The two counts can overlap.
- The namespace probes surround removal and restoration of the template
  parameter scopes including the actual namespace transition. There were
  45 entries and 45 exits. Every transition moved one parameter level.

The per-input field `wall` and each `elapsed` are nanoseconds. The timing
uses `CLOCK_MONOTONIC` around very short regions. Timer overhead, clock
resolution and scheduling affect the totals. The entire measured region
gives a rough ceiling for work one could remove in this build. It cannot
predict Linux speed or resolve individual nanosecond costs. No changes to
the original algorithms or installed compiler are required.

## Reproduce

Use the [native build workspace](../../BUILD.md) and Qt Creator inputs from
[the screen](../qtscreen/). Run in this directory with a fresh output path.

~~~sh
out=$(mktemp -d "$work/scopewalk.XXXXXXXX")
bash build "$work" "$out/base" base
bash build "$work" "$out/probe" probe
python3 -B observe.py "$out/base/cc1plus" "$out/probe/cc1plus" "$out/counts.json" \
  --source "$qmlcomm" --private "$private"
GCC16_SOURCE="$work/src-igcc" python3 -B test_scopewalk.py
~~~

For an existing cross build, compile the output of `generate.py` instead
of `gcc/cp/name-lookup.cc` in a disposable copy. Pass `--sysroot "$sysroot"`
to the runner and omit `--private` if that tree already has the private
QtCore headers. The output contains only per-input counts and durations,
plus host OS and architecture. Keep build directories private.

## По-русски

На девяти файлах Qt Creator при выходе из класса поиск внешнего класса
проверял в среднем 1,91 уровня. Весь измеренный участок вместе со
счётчиками занял около 0,06% времени. Второй кандидат, разворот списка
параметров шаблона при смене пространства имён, встретился 90 раз.
Каждый раз в списке был один элемент. Обе идеи откладываем. Все девять
файлов в двух прогонах дали одинаковые ассемблерные листинги, файлы
зависимостей и диагностику в контрольной и инструментированной сборках.
