# Do the faster C++ tree walks survive post-link optimization?

**The unmodified exp2 source with a different BOLT layout kept its lead in all 72 pairs.** Adding the [early exits](../seen/) for nine terminal node kinds increased the median time per pair by 1.26% relative to that build. With an extra `-O2`, it lost in another 16 of 16 pairs. [По-русски](#по-русски)

The four images in the [measurements](results/) are GNU GCC 16.2, the published exp2, the [ordinary rebuild](../plain/) of exp2 with BOLT `--lite` (`previous`), and a rebuild that also skips child traversal in `cp_fold_r` and `cp_fold_immediate_r` (`leaves`). Both rebuilds use the same archived exp2 execution profile and [post-link options](../layout/optimize). The hashes of the two compiler images before BOLT match those in the earlier C++ tree experiment.

| Input group | Pairs | previous vs exp2 | leaves vs previous | leaves vs exp2 |
|---|---:|---:|---:|---:|
| 4 Qt cases | 32 | −0.91% | +1.26% | +0.35% |
| 5 additional cases | 40 | −0.94% | +1.26% | +0.31% |
| 4 cases with extra `-O2` | 16 | −0.93% | +1.30% | +0.29% |

Each column reports the median of paired elapsed time ratios. Negative is faster. A single compiler runs at a time on one amd64 machine. Each case gets one discarded warm-up round followed by eight rounds (four with `-O2`). All positions and immediate predecessor pairs are balanced. The GCC driver, assembler and libraries are shared. No PCH, live parser, object cache or link. A separate pass checks that object files, dependencies, diagnostics and exit codes match the direct driver.

Before BOLT the shortcut saved 0.61–0.82% within a single executable and 1.26–1.60% in two separately linked images. Here BOLT attributed 5,566,028 of 2,479,964,399 samples in the new image to potentially stale functions. The warning alone cannot explain the reversal. Training each image independently is a separate test. This experiment does not isolate the effect inside a lab session with its own profile.

Run `python3 -B verify_terminal.py` here to check the archived measurements. Add `--source /path/to/gcc-16.2.0` to regenerate the changed translation unit and check its digest. See [the generator](../seen/visit.py), [build](../seen/build), [layout](../layout/optimize) and [runner](measure.py) for the exact inputs and flags.

## По-русски

**После BOLT пропуск лишних обходов дерева C++ замедлил компиляцию во всех 72 парах.** Медиана потери относительно такой же сборки без правки составила 1,26%. С дополнительным `-O2` получили ещё 16 проигрышей из 16, на 1,30% по медиане. В последнем столбце таблицы видно, что обе серии проигрывают и опубликованному exp2 примерно треть процента.

Для сравнения взяли GNU GCC 16.2, обычный exp2 из пакета и две сборки с одинаковыми настройками BOLT `--lite` и сохранённым профилем exp2. В первой (`previous`) использовали исходный код exp2. Во второй (`leaves`) добавили [ранний выход](../seen/#по-русски) для девяти видов узлов в `cp_fold_r` и `cp_fold_immediate_r`. Хеши обоих файлов до BOLT совпадают с проверенными в предыдущем опыте. Тогда эта же правка экономила 0,61–0,82% при переключении внутри одного компилятора и 1,26–1,60% при раздельной сборке.

Цифры в таблице показывают медиану изменения времени в паре. Минус означает ускорение. На одной машине amd64 чередовали четыре компилятора, запускали по одному, первый круг для прогрева исключили. Восемь кругов на файл, с дополнительным `-O2` четыре. У каждого варианта одинаковое число появлений на каждом месте и после каждого соседа. Общие драйвер GCC, ассемблер и библиотеки. Без PCH, сохранённого состояния разбора, кеша объектов и линковки. Отдельно проверены объектные файлы, зависимости, диагностика и коды выхода.

BOLT пометил 5 566 028 из 2 479 964 399 отсчётов изменённого компилятора как потенциально устаревшие. Причину смены знака ещё предстоит установить. Для проверки влияния профиля нужно обучить каждый вариант отдельно. Эту цифру нельзя переносить на сборку через живой сеанс со своим профилем.

Проверка [результатов](results/) из этого каталога — `python3 -B verify_terminal.py`. С параметром `--source /путь/к/gcc-16.2.0` проверяется и воспроизводимость правки в `gcc/cp/cp-gimplify.cc`.
