# What limits the 12-job rebuild?

**One compiler process spent about 3.5 seconds running or waiting. The entire compile and restore phase took about 3.56 seconds.** Optimizing just the disk lookup cannot get this workload to 5×. [По-русски](#что-ограничивает-пересборку-при-12-задачах)

These are medians from the same two pairs per edit as the [parallel report](RESULTS.md). Each process lifetime starts after spawn and ends at wait. It includes scheduling and I/O. Each “longest” value takes a maximum within each run and then the median across runs.

| Cached path, 12 jobs | Header | Header + C++ |
| --- | ---: | ---: |
| Setup including lookup, ms | 730.979 | 732.196 |
| ↳ Lookup within setup, ms | 552.294 | 552.179 |
| Compile, restore and record, ms | 3,554.632 | 3,566.063 |
| ↳ Longest of the two jobs whose object changed, ms | 3,491.868 | 3,502.888 |
| ↳ Longest of the other four jobs, ms | 1,559.375 | 1,555.988 |
| Archive and link, ms | 209.695 | 227.948 |

The indented rows overlap their parent phases. The longest changed job covers about **98.2%** of the compile and restore interval by ratio of medians in each case. The counters group the two jobs together. A [separate serial profile](PHASES.md) measures each file individually.

For a 5× header rebuild against the 9.370 s GCC median, the entire budget is **1.874 s**. Hold that observed process lifetime and archive/link time fixed, remove every other cost, and the estimate is 9.370 / (3.492 + 0.210) ≈ **2.53×**. With the additional source edit it is about **2.51×**. Even in that optimistic accounting the critical job must become about 2.10× and 2.13× faster respectively, or the compiler must safely avoid work on it. These calculations are conditional estimates. New scheduling, less contention or different compiler code can change the measured lifetimes.

To reproduce the aggregation on the machine holding the complete report, run the following command next to the original scripts. It validates the report before printing only the grouped times.

```sh
python3 -B -Werror next/experiments/regions/featureparallel/critical.py \
  /work/feature-parallel1/parallel-2-12-p2.json
```

# Что ограничивает пересборку при 12 задачах

**Один процесс компилятора занимал около 3,5 секунды из 3,56 секунды на весь этап компиляции и восстановления.** Одним ускорением поиска в кеше до 5× здесь не добраться.

В [отдельном последовательном замере](PHASES.md#по-русски) разобрали нагрузку каждого из двух файлов по стадиям GCC.

В таблице выше приведены медианы тех же двух пар на каждую правку, что и в [отчёте](RESULTS.md). Вложенные строки уже входят во время родительского этапа. Для каждого прохода взяли самый долгий процесс среди двух изменившихся объектов и отдельно среди остальных четырёх. Затем посчитали медианы. Интервалы включают ожидание планировщика и ввод-вывод.

По отношению медиан самый долгий из двух процессов для изменившихся объектов занимал около **98,2%** этапа компиляции и восстановления. По этим сводным данным нельзя определить, какой из двух файлов собирался дольше.

Для пятикратного ускорения при исходных 9,370 с на весь цикл после правки заголовка остаётся **1,874 с**. Если сохранить наблюдаемое время самого долгого процесса и упаковки с линковкой, даже при обнулении прочих затрат получим примерно **2,53×**. При одновременной правке C++ выходит около **2,51×**. В таком расчёте самую долгую задачу нужно ускорить примерно в 2,10 и 2,13 раза соответственно либо научиться безопасно пропускать часть её работы. Это оценка для текущих условий. Другой порядок запуска, изменение конкуренции за ресурсы и доработка компилятора способны изменить сами интервалы.

Команда выше на стенде проверяет полный локальный отчёт и выводит только времена для групп без имён файлов и путей.
