# Testing class lookup in one GCC 16.2 image

**Both class-binding paths live in the same `cc1plus`.** This controls for
changes in the placement of unrelated functions when comparing separate
links. Only `cp/name-lookup.cc` changes. The C++ parser is the original
object in both modes.

[generate.py](generate.py) derives the second implementation from the
[earlytypes generator](../earlytypes/generate.py). It retains the guards
for the main class variant, base information, conversion operators,
modules and anonymous aggregates. A wrapper around the two-argument
`get_class_binding` selects between two non-inlined bodies. It reads
`IGCC_TEST_EARLYTYPES` once per process and emits one marker when the
selector is provided. This is an instrumented test build only. The
three-argument overload is untouched.

## Native x86-64 measurement

GCC 16.2 ran eight pairs per input with seed `162053`. The table shows
median elapsed time for the modified lookup divided by time for the
original lookup within each pair. A ratio below 1 means a shorter compile.

| Input | B/A | Faster pairs |
|---|---:|---:|
| 4,096 fields | 0.694593 | 8/8 |
| 4,096 methods | 0.621981 | 8/8 |
| 4,096 aliases | 0.585081 | 8/8 |
| Qt Creator `changestatecommand.cpp` | 0.993902 | 8/8 |
| Qt Creator `imagecontainer.cpp` | 0.995007 | 8/8 |
| Qt Creator `instancecontainer.cpp` | 0.994959 | 8/8 |

Across the 24 Qt pairs, the median elapsed time ratio was **0.994185**
and the CPU time ratio was **0.994242**. Median baseline elapsed time
was 1,060.75 ms. Ratios grouped by run order were 0.994169 for AB and
0.994529 for BA. Summing times across all three inputs in each block
gave a median block ratio of 0.994576, ranging from 0.993876 to 0.994939.
The 0.58% reduction applies to this three-file sample at the `cc1plus`
stage. The generated classes deliberately stress a single lookup path.

The A/A run selected the original implementation on both sides with the
same seed and eight pairs per Qt input. Elapsed B/A was **1.000524**
(9/24 below 1) and CPU B/A was 1.000451 (9/24 below 1). The individual
elapsed ratios for state, image and instance were 0.999821 (4/8),
1.000847 (2/8) and 1.000399 (3/8). The AB and BA medians were 0.999828
and 1.000618. The median block ratio was 1.000398, with a range of
0.999737 to 1.001153. This control estimates variation for the three
inputs and one machine.

On [six additional Qt Creator inputs](../qtscreen/#native-x86-64-result-for-class-lookup)
the modified path was also faster in 24/24 pairs. The median of the
elapsed time ratios for whole blocks was 0.997006.

## Reproduce

Use the [native ThinLTO workspace](../../BUILD.md) and
[exprstack Qt inputs](../exprstack/). Run from this directory with
`work` set to the parent of `native` and `src-igcc`.

~~~sh
out=$(mktemp -d "$work/earlypaired.XXXXXXXX")
bash build "$work" "$out/dual" paired
img=$out/dual/cc1plus
python3 -B run.py "$img" "$out/ab" --source "$qmlcomm" --private "$private" --rounds 8 --seed 162053
python3 -B run.py "$img" "$out/aa" --source "$qmlcomm" --private "$private" --rounds 8 --seed 162053 --negative --cases state image instance
GCC16_SOURCE="$work/src-igcc" python3 -B test_earlypaired.py
~~~

The [shared timing harness](../parmtail/paired.py) warms up each side,
then uses a recorded random seed to shuffle the cases and choose ABBA or
BAAB independently for each case in each block. Every invocation must
emit exactly one valid selection marker. Assembly, dependencies and the
remaining diagnostics must match. The negative control runs the original
path on both sides. Generated classes are byte-identical to the nine
[earlytypes scaling inputs](../earlytypes/scale.py), checked in the tests.

The [Mac smoke test](results/mac-smoke.json) used arm64 host executables
targeting Linux x86-64. Two pairs per input exercised both selectors.
The times varied sharply across the three Qt inputs, so this run verifies
the protocol only. A differential run in one binary still has distinct
addresses for the two local implementations and the cost of dispatch.

## По-русски

Сравниваем два пути поиска имени внутри одного бинарника. В одном случае
GCC выполняет обычный поиск типа и значения, в другом сначала проверяет,
можно ли за один проход доказать отсутствие имени в открытом классе.
Меняется только перегрузка с двумя параметрами. Код парсера остаётся
одинаковым. Проверка с `--negative` запускает исходный путь с обеих сторон
и показывает разброс самого замера. Две пары на Mac нужны для проверки
процедуры. По ним нельзя делать вывод о скорости сборки Qt.

На x86-64 с GCC 16.2 изменённый поиск сократил время компиляции трёх
файлов Qt Creator во всех 24 парах. Медианное снижение составило
**0,58% по времени и 0,58% по CPU**. От порядка запусков результат
зависел слабо. Когда обе стороны использовали исходный поиск, медиана
сменилась на +0,05% по времени, а выигрышей осталось 9 из 24.
На специально созданных классах с 4 096 объявлениями
снижение достигало 30,5–41,5%. Эти замеры относятся к вызову
`cc1plus`. Время полной сборки проекта здесь не измерялось.
