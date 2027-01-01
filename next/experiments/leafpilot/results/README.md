# Clean builds with a private GCC 16.2 C++ frontend

[По-русски](#по-русски) · [Implementation](../../foldreuse/) · [Package and CMake](../addon/) · [Measurements](qt.json)

**11.54 s → 11.44 s at `-O0 -g`. 14.63 s → 14.55 s at `-O2 -g`.** These are clean builds of a Qt Creator component compared with the installed igcc 0.5 preview on the same machine. This is a small pilot with two pairs per row. The gains are under 1% against the installed compiler. There is no estimate here for a 9,000-file project.

### Where the difference comes from

GCC's C++ frontend walks expressions and folds parts of them into simpler forms. [The candidate](../../foldreuse/rows.inc) keeps a bounded table for short lookups, handles terminal nodes directly and lets GCC handle overflow. Each compiler process starts with empty tables. No previous build, cache server or precompiled header is involved.

The matched control has the same GCC source, build flags and host optimizations except for the change under study. For post-link tests both images used LLVM BOLT and independent profiles collected with the same training procedure. Training did not use this Qt module. The installed control is the existing igcc exp2 build with its own layout. Comparing only with a freshly linked control would hide the regression in row two.

| Options | Candidate layout | Control | Control s | Pilot s | Wall time saved | CPU time saved |
|---|---|---|---:|---:|---:|---:|
| `-O0 -g` | Before BOLT | Matched | 11.891 | 11.712 | 1.50% | 1.63% |
| `-O0 -g` | Before BOLT | Installed exp2 | 11.521 | 11.692 | −1.49% | −1.55% |
| `-O0 -g` | BOLT | Matched | 11.607 | 11.439 | 1.45% | 1.38% |
| `-O0 -g` | BOLT | Installed exp2 | 11.542 | 11.440 | 0.89% | 0.85% |
| `-O2 -g` | BOLT | Matched | 14.637 | 14.557 | 0.55% | 1.04% |
| `-O2 -g` | BOLT | Installed exp2 | 14.630 | 14.552 | 0.53% | 0.74% |

Each row runs control, pilot, pilot, control. Times are medians. The percentages are medians of `1 − pilot/control` computed within each pair, using nanoseconds before rounding. No outlier filtering.

### Setup and verification

Ryzen 5 3600, Debian amd64, Qt 6.8.2, GNU C++20, CMake and Ninja at `-j6` with mold. One target contains 46 Qt Creator sources and one generated moc source. Every timed run starts with an empty build for the library and application. It includes the 47 compilations, archive and link. Project configuration, the test consumer object and verification are outside the clock. The driver executes the requested `cc1plus` directly without a compiler launcher, unity build, PCH or object cache.

Within each row, [qt.py](../qt.py) checks the object and dependency files, static archive and member list, linked executable, output of the consumer, Ninja graph and subsequent no-op build. The absolute build directories vary **between** rows. Debug paths can therefore differ across rows. See the [separate frontend tests](../../foldreuse/#checks) for diagnostics, forced collections and table overflow. Both the pre-BOLT and final images agreed on 2,048 further C++ cases, 1,508 compiled and 540 rejected. The final post-link images were also reproduced byte-for-byte from the pre-BOLT pair and the profiles in the source archive.

### Recalculate

~~~sh
python3 -B -Werror next/experiments/leafpilot/results/measurements.py
~~~

Each array in [qt.json](qt.json) contains control wall time, control CPU time, pilot wall time and pilot CPU time, all in nanoseconds. `images` lists the two frontend SHA-256 values in control and pilot order. The checker pins both images, the control type and the options. Pass `--local DIR` to compare with six original result files produced by [the build recipe](../#reproduce-on-debian-amd64) in the directories listed in `compare_private`. The public table alone cannot verify machine timings or compiler outputs.

## По-русски

Для чистой сборки на 47 объектах Qt Creator ускорили обработку выражений в `cc1plus`. Частые обращения проходят через небольшие таблицы с ограниченным размером. При переполнении включается штатный механизм GCC. На каждом запуске таблицы пустые. Между сборками ничего сохранять не нужно.

Важны обе контрольные версии из таблицы. При одинаковой сборке фронтенда оптимизация сэкономила 1,45% времени на `-O0 -g`. По сравнению с установленным igcc exp2 выигрыш составил 0,89% на `-O0 -g` и 0,53% на `-O2 -g`. Без оптимизации расположения кода с помощью BOLT опытная версия проигрывала установленной на 1,49%.

В каждой строке две пары запусков с обратным порядком. Время включает компиляцию библиотеки с нуля, создание архива и линковку. Сборка с кешем и правки файлов здесь не измерялись. Сходство выходных файлов проверено внутри каждой серии, где совпадают пути отладки. Для прогноза на большую сборку нужны другие независимые проекты и больше повторений.
