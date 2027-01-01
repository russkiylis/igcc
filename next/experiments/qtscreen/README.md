# Six heavier Qt Creator inputs for GCC frontend experiments

**The new set takes about three times as much CPU time as the original three files combined.**
All six are unmodified Unix translation units from Qt Creator's
`QmlPuppetCommunication`. The [manifest](manifest.json) fixes the set and
source hashes before any trial is measured. [По-русски](#по-русски)

Two experiments use the combined nine-file set on Debian x86-64. See [missing header paths](../pathmiss/) for a comparison against a same-compiler control, and [short C++ traversals](../shortwalk/) for a 0.69% median reduction in elapsed time. Both used a switch inside one executable. Both include raw measurements.

## Baseline and selection

The [census](results/mac-census.json) used the exp2 macOS arm64 frontend
targeting Linux x86-64 with Qt 6.8.2, GNU++20, `-O2`, PIC, no PCH and no build
cache. A digest-pinned CMake list contains 46 Unix source files. Forty-five
compiled. The Mac sysroot lacked the Linux mkspec header `qplatformdefs.h`
for `sharedmemory_unix.cpp`. The generated MOC translation unit is outside
the source list. This measures direct `cc1plus` invocations through assembly
generation, excluding the assembler, linker and build system.

The first pass shuffled the source order using seed 162053. The second
pass ran in reverse. Assembly, diagnostics and dependency digests matched
between passes for every compiled file. The original three files were
ineligible for the new set. We required `nodeinstanceserverinterface.cpp`
for its many metatype registrations, then chose the largest remaining input
in each of these rankings in turn — CPU time, assembly bytes, dependency
count, CPU time and assembly bytes. The rankings use the first pass only.
Re-selecting on the reversed pass would replace `preview` with
`createscenecommand.cpp`. We retained the original six.

| Group | Case | Source | CPU ms, first / reverse | Assembly bytes | Dependencies |
|---|---|---|---:|---:|---:|
| heavy | node | nodeinstanceserverinterface.cpp | 4186 / 4388 | 1,907,608 | 594 |
| heavy | values | valueschangedcommand.cpp | 1474 / 1763 | 241,179 | 495 |
| heavy | children | childrenchangedcommand.cpp | 1422 / 1510 | 189,771 | 474 |
| heavy | events | inputeventcommand.cpp | 1096 / 1088 | 36,964 | 520 |
| heavy | preview | statepreviewimagechangedcommand.cpp | 1291 / 1326 | 137,192 | 483 |
| heavy | information | informationchangedcommand.cpp | 1269 / 1237 | 137,715 | 482 |
| legacy | state | changestatecommand.cpp | 919 / 1035 | 11,015 | 478 |
| legacy | image | imagecontainer.cpp | 1163 / 1316 | 126,830 | 503 |
| legacy | instance | instancecontainer.cpp | 1019 / 1175 | 50,664 | 467 |

Total CPU time was 10.74 / 11.31 seconds for the new six and 3.10 / 3.53
seconds for the previous three. These runs are from one component and host.
They cannot establish speed on a large clean build or an incremental rebuild.

## Native x86-64 result for class lookup

The [earlytypes single-image test](../earlypaired/) used GCC 16.2,
seed `162053`, `--group heavy` and `--rounds 4`. Each elapsed ratio is
the median of four pairs with the modified lookup divided by the original.
The modified path was faster in all four pairs for every input.

| Case | Elapsed B/A |
|---|---:|
| node | 0.998439 |
| values | 0.996161 |
| children | 0.998077 |
| events | 0.993256 |
| preview | 0.995875 |
| information | 0.995854 |

Summing the six inputs in each balanced block gave a median B/A of
**0.997006**, ranging from 0.996752 to 0.997259. Across the 24 pairs the
median elapsed ratio was 0.996286, with AB at 0.996451 and BA at 0.996286.
The baseline median was 1,502.16 ms. CPU B/A was 0.996665 (24/24 faster).
Omitting the longest input gave 0.995875 elapsed (20/20 faster). The
six-file screen therefore also showed a small gain in `cc1plus`. It
covers one Qt Creator component and two balanced blocks.

## Compare

Run from this directory. Set `qmlcomm` and `private` as for [exprstack](../exprstack/).
Set `dual` to the private `cc1plus` from [earlypaired](../earlypaired/) or use
the analogous [parmtail](../parmtail/) build with `--switch parmtail`.
For a cross frontend, add `--sysroot "$sysroot"` and omit `--private` if
the private Qt headers are inside that sysroot.

~~~sh
out=$(mktemp -d "$work/qtscreen.XXXXXXXX")
python3 -B run.py "$dual" "$out/ab" --source "$qmlcomm" --private "$private" --switch earlytypes --group heavy --rounds 4 --seed 162053
python3 -B run.py "$dual" "$out/aa" --source "$qmlcomm" --private "$private" --switch earlytypes --negative --rounds 8 --seed 162053
python3 -B run.py "$base" "$out/links" --source "$qmlcomm" --private "$private" --trial "$trial" --group all --rounds 8
QMLCOMM="$qmlcomm" python3 -B test_qtscreen.py
~~~

Use `--group heavy` (default) for six new inputs, `legacy` for the original
three or `all` for all nine. A single-image test requires a compiler built
with the selector for the requested experiment. The shared runner sets
`IGCC_TEST_NAME` to 0 or 1 and requires one `igcc-name-mode=0` or
`igcc-name-mode=1` marker for a switch called `name`. The negative control
uses 0 for both sides. Ordinary two-image comparisons use `--trial`.
They also reflect layout differences between the links.

After one discarded warm-up pair per input, each block contains a randomly
ordered sweep of all cases. Every case independently gets ABBA or BAAB,
giving two pairs in each block. The input, assembly, diagnostic and
dependency digests must stay constant for each case. The report includes
times in nanoseconds. First read the block ratio, calculated as the
median of trial/control time sums over balanced sweeps. Also compare
the pooled median, the two orders and `heavy_without_node`. The largest
file can move the total in a different direction than the median.

The [Mac smoke test](results/mac-smoke.json) exercised both earlytypes
paths on every heavy input. It used just one block. The total ratio was
0.9880, the pooled median 1.0153 and the total without node 1.0349.
The run checks the harness only.

## Audit the workload

Run a census independently of any compiler change. Add `--mkspec` with the
Qt Linux `linux-g++` directory when it is outside the sysroot. A new local
selection goes into a fresh file. It does not replace the frozen comparison.

~~~sh
python3 -B census.py "$base" "$qmlcomm" "$out/first" --private "$private"
python3 -B census.py "$base" "$qmlcomm" "$out/back" --private "$private" --reverse
python3 -B select_cases.py "$out/first/report.json" "$out/local.json" --repeat "$out/back/report.json" --evidence "$out/census.json"
~~~

## По-русски

На всех девяти файлах провели два опыта под Debian x86-64. Для [поиска отсутствующих заголовков](../pathmiss/#по-русски) есть контрольный запуск одного и того же компилятора. В опыте с [короткими обходами структур C++](../shortwalk/#по-русски) медиана выигрыша составила 0,69%. В обоих случаях варианты переключали внутри одного исполняемого файла. Исходные замеры доступны по ссылкам.

К прежним трём файлам Qt Creator добавили шесть более тяжёлых. Выбор
зафиксировали по исходному компилятору до проверки изменений. На Mac
прошли 45 файлов дважды, в прямом и обратном порядке. Оставшийся файл
требует заголовка Linux, которого не было в sysroot. Во всех 45 случаях
совпали диагностика, ассемблер и файлы зависимостей.

У `nodeinstanceserverinterface.cpp` много регистраций метатипов. Этот
файл один занял 4,19–4,39 секунды процессорного времени, больше прежних
трёх вместе. Поэтому в отчёте отдельно выводится результат без него.
Смотри на сумму времени каждого блока, медиану отдельных пар и оба
порядка запуска. Если итог зависит от одного большого файла или порядка
команд, вывод о всей сборке пока преждевременен.

На Linux x86-64 с GCC 16.2 ускоренный поиск имени внутри класса выиграл
24 из 24 пар на шести дополнительных файлах. По сумме времени файлов
внутри блока выигрыш составил около **0,30%**, по медиане отдельных
пар около **0,37%**. Без самого тяжёлого файла осталось 20 побед из 20.
Это два блока измерений стадии `cc1plus` на одном компоненте Qt Creator.
