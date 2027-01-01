# One traversal for a sequence-point warning

**GCC walks to the end of a list before it knows whether it needs to append anything.** The [candidate](merge.inc) uses the equality scan to track the link instead. On x86-64 a merge into 16 entries with one additional entry took 16.86 ns compared with 20.31 ns for the original function in a synthetic test. We have no estimate for whole builds. [По-русски](#по-русски)

In GCC 16.2 `gcc/c-family/c-common.cc`, `merge_tlist` is called during `-Wsequence-point` analysis. The input can be empty. Every match in the destination lacking a writer must be updated, including duplicates. The candidate keeps the entire equality scan, reuses the tail link only after a miss and saves the next input before changing the list. This preserves the order of comparisons. Long merges still have quadratic worst-case cost.

| Incoming nodes | GCC body, ns | Fused, ns | Fused / original | Early return only / original | Unchanged pair |
|---:|---:|---:|---:|---:|---:|
| 0 | 7.62 | 1.67 | 0.220 | 0.217 | 1.016 |
| 1 | 20.31 | 16.86 | 0.827 | 1.015 | 1.005 |
| 2 | 36.55 | 32.97 | 0.902 | 1.006 | 1.000 |
| 8 | 129.35 | 125.35 | 0.969 | 0.998 | 1.001 |
| 16 | 324.71 | 322.09 | 0.989 | 1.001 | 0.999 |

Medians of six alternating pairs, GCC 16.2 `-O3`, x86-64. Ratios are computed within each pair. All use a repeated destination, copy mode, fixed pool and a simplified equality predicate. The real warning machinery and real GCC trees cost more. The longer cases are not a robust win across machines. In a separate Apple Clang run, the 16-node ratio was 1.023 for the candidate and 0.962 for the control. This change stays outside the packages.

The independent correctness pass checked 69,696 traces per candidate against the original on both architectures. It compares the addresses and contents of all nodes including unused inputs, allocation count, head pointer, and every pair of compared expression identifiers. Destination and incoming lengths each range from 0 to 32. It includes duplicate keys, distinct pointers comparing equal, both copy modes, and missing writers. The two original lists are disjoint. The offline test uses a small array model and the same traces. Neither test can confirm full compiler diagnostic equivalence.

~~~sh
cd next/experiments/seqmerge
python3 -B test_seqmerge.py
python3 -B summary.py results amd64
for mode in fused empty control
do
  python3 -B generate.py "$PRISTINE_GCC_16_2" --variant "$mode" >"local-$mode.txt"
done
python3 -B summary.py . local
python3 -B generate.py "$PRISTINE_GCC_16_2" --audit
python3 -B generate.py "$PRISTINE_GCC_16_2" --variant empty --audit
~~~

## По-русски

GCC заранее обходит список до конца, даже когда список добавлений пуст. В пробном варианте поиск совпадений сам запоминает адрес последней ссылки. Если запись уже встречалась, нужно обновить **все** совпадения без автора записи. Прервать поиск на первом нельзя.

На x86 при добавлении одного узла в список из 16 эта функция заняла 16,86 нс вместо 20,31 нс. Пустой случай тоже стал быстрее. На длинных списках выигрыш мал, а на Mac один такой тест замедлился. Это модель со сравнением по условному признаку. Полное время сборки и сообщения настоящего компилятора она не измеряет. Для каждой из двух правок на обеих архитектурах сверили по 69 696 вариантов списков с исходной функцией GCC. В пакет правка не входит.
