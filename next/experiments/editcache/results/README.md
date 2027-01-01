# What changes with igcc-edits

**A shared Qt setting and a C++ function changed together.** With 12 jobs, the three tested rebuilds fell from about 9.45 s each to **2.87–5.09 s**. Editing a single `.cpp` took 1.53 s with the old policy and 1.54 s with edits2. An empty cache cost 1.27 s extra. The driver and the cache can deliver very different results depending on the change.

[По-русски](#по-русски) · [Install and configure](../../../../docs/QUICKSTART.md#rebuild-after-a-shared-header-changes) · [Code](../../../../src/igcc.c) · [Package hashes](edits2.json)

### A linked Qt Creator build, 12 jobs

~~~text
                         filesystemwatcher + C++
Old policy     ███████████████████████████████    9.43 s
edits2         █████████                          2.87 s

                         datestring + C++
Old policy     ████████████████████████████████   9.46 s
edits2         ████████████████                   4.84 s

                         Cold build
Old policy     ████████████████████████████████   9.45 s
edits2         ████████████████████████████████████  10.72 s
~~~

One bar unit is approximately 0.30 seconds. Times in the tables are wall seconds. **Old policy** is `IGCC_CACHE=auto` with ccache dependency mode on these `-MD` commands. **edits2** is the default adaptive policy. `preprocess` always allows the additional lookup after a direct miss. `off` runs the same compiler without ccache. No policy changes GCC code generation flags.

| Change | Objects differing / scheduled | off | Old policy | preprocess | edits2 | Hits with edits2 |
|---|---:|---:|---:|---:|---:|---:|
| Empty cache | — / 47 | 9.344 | 9.453 | 10.607 | 10.723 | 0 |
| One C++ body | 1 / 1 | 1.526 | 1.529 | 1.729 | 1.537 | 0 |
| Timestamp only | 0 / 47 | 9.402 | 0.414 | 0.536 | 0.419 | 47 direct |
| Header comment | 0 / 47 | 9.376 | 9.497 | 1.972 | 2.002 | 47 |
| `datestring` + C++ | 3 / 47 | 9.449 | 9.459 | 4.818 | 4.844 | 42 |
| `filesystemwatcher` + C++ | 1 / 47 | 9.405 | 9.427 | 3.081 | 2.867 | 46 |
| `permissions` + C++ | 1 / 47 | 9.372 | 9.481 | 4.949 | 5.089 | 40 |
| `itemmodel` alone | 12 / 47 | 9.349 | 9.426 | 10.676 | 10.679 | 0 |

The functional edit changes `TokenCommand::tokenNumber` and the observed result from 29 to 36. The first two header controls do not change a single object. A match requires more than equal final machine code. For `itemmodel` every translation unit missed, even though only 12 objects changed. That rebuild regressed by 13%. The measured speedups for the three mixed edits are **1.95×, 3.30× and 1.86×** relative to the old policy. Each ratio is the median of two within-round ratios. The bars and tables use medians of the two absolute times instead.

### Two jobs, same mixed edits

| Change | Objects differing / scheduled | off | Old policy | preprocess | edits2 | Hits with edits2 |
|---|---:|---:|---:|---:|---:|---:|
| Empty cache | — / 47 | 29.216 | 29.492 | 34.592 | 34.668 | 0 |
| One C++ body | 1 / 1 | 1.517 | 1.511 | 1.729 | 1.524 | 0 |
| `datestring` + C++ | 3 / 47 | 29.167 | 29.575 | 10.093 | 9.912 | 42 |
| `filesystemwatcher` + C++ | 1 / 47 | 29.213 | 29.580 | 6.606 | 6.383 | 46 |

Two jobs left more of the original work on the critical path. The two edits were **2.98× and 4.63×** faster than the old policy, with an empty-cache cost of **5.18 s**. This compares the same job count on both sides. For the shortest elapsed rebuild in these tests use the available parallelism.

### Second application with its original CMake build

[Qt Creator sdktool](sdk.json) was built from its upstream standalone project with 25 objects, Qt AutoGen, Ninja, mold, `-O0 -g0` and six jobs. We changed only the private copy of the sources. The first save moves a line of help text into a macro in `operation.h` and changes what the user sees. The second edit changes the macro again, without touching the C++ file. The third adds a comment. Each save schedules 22 compilations. We used one build and cache per mode through all three saves.

| Action | Objects changed | off | Old policy | edits2 | Hits with edits2 |
|---|---:|---:|---:|---:|---:|
| Empty cache | — | 6.965 | 7.041 | 8.084 | 0 |
| C++ and header | 1 | 6.896 | 6.968 | 2.588 | 21 |
| Header with new help text | 1 | 6.870 | 6.950 | 2.826 | 21 |
| Header comment | 0 | 6.871 | 6.934 | 1.368 | 22 |
| **All four builds** | | 27.601 | 27.893 | **14.866** | |

Two edits changed the actual executable and `sdktool --help` output. They were **2.69× and 2.46× faster** than the old policy. Only the comment reached 5.07×. The script checks all objects, the dependency lists from Ninja, static libraries, binary, exact help output and the subsequent no-op. Each [row](sdk.json) omits CPU time and reports `[policy, action, wall_ns, direct_hits, preprocessor_hits, misses]`.

### A sequence of saves in one build

Here one cache and one CMake directory survive the edits. Every step starts from the preceding executable. The final step reverts `filesystemwatcher` and the comment and changes `datestring`, while keeping the modified C++ function.

| Action at `-j12` | Different objects since previous step | off | Old policy | preprocess | edits2 |
|---|---:|---:|---:|---:|---:|
| Empty cache | — | 9.458 | 9.460 | 10.646 | 10.684 |
| Edit one C++ body | 1 | 1.531 | 1.523 | 1.750 | 1.520 |
| Change `filesystemwatcher` in header | 0 | 9.355 | 9.451 | 1.955 | 2.970 |
| Change header comment | 0 | 9.388 | 9.489 | 1.955 | 1.969 |
| Switch to `datestring` | 2 | 9.413 | 9.453 | 4.840 | 4.825 |
| **Four edits only** | | 29.687 | 29.916 | 10.501 | **11.283** |
| **Whole sequence** | | 39.145 | 39.376 | 21.147 | **21.967** |

**Which mode should I try?** The adaptive driver avoided about 0.23 s of preprocessing on a C++ save. On the very next header edit, the cache had no preprocessed result for that object. It needed one compile while `preprocess` could reuse all 47. If your workflow frequently alternates source and header changes, try `IGCC_CACHE=preprocess`. The unmodified driver policy is a good control for cold builds and broad changes.

### What was measured

One AMD Ryzen 5 3600 running Debian 13 amd64. The main fixture uses Qt Creator 16.0.1 QmlPuppetCommunication, Qt 6.8.2, igcc exp2 GCC 16.2.0, ccache 4.11.2. The driver is the one unpacked from [this deb](edits2.json). All four arms use the same native GNU compiler, a CMake/Ninja test project, 47 C++ objects built with `-std=gnu++20 -O0 -g -fPIC`, archive and executable. No PCH, unity, compiler launcher, resident parser or selective index. Qt headers are a private copy for testing. No system file changes.

The independent study starts each round with fresh cache directories. Each isolated edit of that library starts from a copy of that policy’s unedited cache. The two consecutive studies use persistent caches. We ran two rounds with reversed policy order. Timing covers the build command through linking. Configuration, cache resets, command and output validation are outside those times. A no-change rebuild must schedule no work. The harness compares object bytes and dependencies, archive members, binary and observed application result against the uncached control for each state. The counts report hits from ccache, not an estimate from object equality. Two rounds on one library do not predict a whole Qt build.

### Check or reproduce

Run `python3 -B next/experiments/editcache/measurements.py` from the repository root. The compact rows are `[policy, edit, wall_ns, cpu_ns, direct_hits, preprocessor_hits, misses]`. [Isolated 12-job edits](edits2-j12.json) · [Two jobs](edits2-j2.json) · [Consecutive edits](series.json) · [Earlier driver](edits1-j12.json)

To repeat the native study, prepare the [fixed Qt fixture](../../regions/featureninja/) in a scratch directory, with the matching source, private Qt headers and generated moc input. Use a new output directory for each run. The source archive embedded in the add-on contains its build recipe and smoke checks. These benchmark scripts also need the repository. For sdktool use the original Qt Creator 16.0.1 source archive as `$CREATOR` in the last command.

~~~sh
d=next/experiments/editcache
base=/usr/lib/igcc/toolchains/16/bin/g++
tool=/usr/lib/igcc-edits/bin/ig++
python3 -B "$d/study.py" "$base" "$tool" "$source" "$work/run12" \
  --private "$private" --autogen "$autogen" --frozen --jobs 12 --pairs 2 --adaptive-default \
  --edits body touch comment datestring-token filesystemwatcher-token permissions-token itemmodel
python3 -B "$d/verify_policy.py" "$work/run12/policy.json" --jobs 12 --pairs 2 \
  --edits body touch comment datestring-token filesystemwatcher-token permissions-token itemmodel
python3 -B "$d/study.py" "$base" "$tool" "$source" "$work/run2" \
  --private "$private" --autogen "$autogen" --frozen --jobs 2 --pairs 2 --adaptive-default \
  --edits body datestring-token filesystemwatcher-token
python3 -B "$d/series.py" "$base" "$tool" "$source" "$work/series" \
  --private "$private" --autogen "$autogen" --frozen --jobs 12 --adaptive-default
python3 -B "$d/sdk.py" "$CREATOR" "$tool" "$work/sdk.json" --jobs 6 --rounds 2
~~~

## По-русски

**Когда одновременно меняются функция и общий заголовок Qt**, на 12 задачах три проверенные пересборки ускорились в **1,95, 3,30 и 1,86 раза**. Например, после изменения `filesystemwatcher` и кода функции из 47 объектов ccache вернул 46. Сборка с линковкой заняла 2,87 с вместо 9,43 с. Проверочная программа вернула 36 вместо 29. Это подтверждает, что новая функция действительно попала в сборку.

В первой таблице выше приведены медианы времени в секундах. Столбец `off` показывает тот же компилятор с отключённым кешем. `Old policy` повторяет штатную стратегию igcc exp2 на командах с `-MD`. `preprocess` разрешает дополнительную проверку после препроцессора, `edits2` выбирает стратегию автоматически. Число объектов в первой колонке с цифрами показывает, сколько из назначенных Ninja компиляций в итоге дали другой объект.

Цена дополнительной проверки заметна на пустом кеше. Время выросло с 9,45 до 10,72 с. С изменением `itemmodel` тоже стало хуже, с 9,43 до 10,68 с. Изменились двенадцать объектов, но проверку кеша не прошёл ни один из 47. При сохранении одного `.cpp` один объект пришлось собрать в любом случае, и обе версии уложились в 1,54 с. Обновление времени файла без правки и правка комментария вынесены отдельно. Они не меняют код программы.

**При двух задачах** для `datestring` вместе с правкой C++ вышло 9,91 с вместо 29,57 с. Для `filesystemwatcher` вместе с той же правкой C++ — 6,38 с вместо 29,58 с. Внутри пар получили выигрыш в **2,98 и 4,63 раза**. Первая сборка с пустым кешем стала дольше на 5,18 с. При 12 задачах время в секундах для этих правок меньше, хотя относительный выигрыш скромнее.

**Второе приложение** — sdktool из того же Qt Creator. Мы оставили исходные файлы настройки CMake проекта и меняли текст справки. Из 25 объектов при каждой правке Ninja назначал 22 компиляции. При изменении программы ccache вернул 21 объект. Первая правка исходника и заголовка заняла 2,59 с вместо 6,97 с, вторая правка одного заголовка — 2,83 с вместо 6,95 с. В обоих случаях программа действительно показала новую справку. Ускорение в 5,07 раза получили **только для комментария**. Вся серия из первой сборки и трёх правок заняла 14,87 с вместо 27,89 с при шести задачах.

**В повседневной работе** одну папку сборки обычно используют много раз. Мы сохранили её вместе с кешем между четырьмя правками. Время пересборок суммарно сократилось с 29,92 до 11,28 с. Если включить и первую сборку, весь цикл занял 21,97 с вместо 39,38 с. Две из четырёх правок затронули заголовок без изменения объектов.

Если ты часто чередуешь сохранение исходника и заголовка, попробуй `IGCC_CACHE=preprocess`. В этой последовательности он показал 21,15 с за весь цикл. По умолчанию `adaptive` сэкономил 0,23 с после правки функции. При следующей правке заголовка для этого объекта ещё не было записи по результату препроцессора, и его пришлось собрать снова. Режим `preprocess` вернул все 47 объектов.

**Как проверяли.** На одном Ryzen 5 3600 дважды собрали библиотеку QmlPuppetCommunication из Qt Creator 16.0.1 в каждом режиме, меняя порядок запусков. Каждый режим использовал один и тот же GCC 16.2 из exp2, драйвер из проверенного пакета и ccache 4.11.2 в Debian 13 amd64. Использовали CMake и Ninja без PCH, unity и дополнительных лаунчеров. Время включает компиляцию, архивацию и линковку. Настройку проекта и сверку результатов измеряли отдельно. Для независимых правок копировали кеш неизменённого проекта. Для последовательной серии сохранили весь прогресс. В каждой точке сравнили объекты, зависимости, архив, исполняемый файл и поведение программы с контрольной сборкой без кеша.

[Установка и пример для своего проекта](../../../../docs/QUICKSTART.md#пересборка-после-изменения-общего-заголовка) · [Проверить числа](../measurements.py)

В таблицах стоят медианы двух замеров в секундах. Коэффициенты считаются по парам прогонов до округления. Это данные одного компонента на одном компьютере. Для оценки на своём проекте отдельно измерь чистую сборку, обычное изменение исходника и изменение общего заголовка.
