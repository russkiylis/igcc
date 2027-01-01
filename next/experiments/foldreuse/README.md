# Reusing small tables during C++ folding

**A bounded index checks up to four entries before falling back to GCC.** The
three fold maps and one walk reserve about 212 KiB together on a 64-bit host.
An independent check compares lookups, duplicate decisions and compiler
products with GCC 16.2. [По-русски](#по-русски)

The experiment changes only `gcc/cp/cp-gimplify.cc`. It includes the
[existing terminal-node exclusions](../seen/). There is no build cache,
precompiled header or persistent state across compiler processes. It does
not change the installed compiler.

## Native x86-64 measurements

The control and candidate used the **same optimized GCC 16.2 build before
BOLT**, linked separately. Ratios below are candidate time divided by
control time. Lower is better. Both workloads used Qt Creator's
QmlPuppetCommunication sources without PCH or a build cache.

| Workload | Comparison | Wall ratio | CPU ratio |
|---|---|---:|---:|
| Nine Qt translation units at `-O2` | Median of 36 pairs, 36 elapsed wins | 0.978508 | 0.978440 |
| Complete Qt module at `-O0 -j6` | Two clean pairs in opposite order | 0.984997 | 0.983718 |

Across the nine files the ratio of summed CPU times was 0.981154. The
parallel module builds took 11.8717 and 11.9098 seconds for the control,
11.6896 and 11.7351 seconds for the candidate. This gives a control to
candidate ratio of 1.015232 for elapsed time and 1.016551 for CPU time.
Two pairs are a pilot. They cannot predict the build time of a large
application or the effect of applying BOLT afterwards.

## What the index remembers

* Each of GCC's three flag domains has a separate 4,096-entry table. Four
  pointer pairs fit on one aligned 64-byte line on a 64-bit host. A byte per
  group says how many entries are valid. Only full pointer equality matches.
* Full groups spill into the original GCC map. Entries never migrate or get
  evicted during a pass. A new insertion always probes again after recursion.
  Both explicit clearing and recreation of a deletable GCC map reset the
  corresponding counts before any old pointers are examined.
* An outer walk gets a separate 2,048-key table. A nested walk uses its own
  ordinary GCC set. The immediate-function pass still completes before the
  next pass and the visited set is cleared between them.
* `lean` has no environment selector. `paired` uses
  `IGCC_TEST_FOLDREUSE=0` for a control and `1` for the candidate. This
  measures the whole change including terminal exclusions. Only the
  separately linked `base` uses an unmodified GCC translation unit.
  `audit` also maintains independent GCC tables and aborts on disagreement.
  Timing runs exclude this work.

## Checks

Both hosts matched all 257 exit statuses, assembly outputs where present
and dependency files. On each host 140 of the first 228 cases compiled
and 88 were rejected. The 20 additional stress checks and the nine Qt
files all compiled and matched the control diagnostics immediately.

| Host, both targeting Linux x86-64 | Identical diagnostics on first run | Matched another control run |
|---|---:|---:|
| Native Linux x86-64 | 253 | 4 |
| Mac arm64 | 254 | 3 |

On the native host the nine Qt files made 4,928,689 map queries, with
1,129,417 hits, 3,251,733 writes and 152,013 resets. GCC's backing map
handled 60,050 queries and 38,166 writes. Of 233,631 walks, 27,992 were
nested. The audit checked 4,488,360 visits including 73,118 duplicates.
The outer walks sent 1,572 visits to the overflow set. These counts can
vary with compiler configuration and process layout.

The large `igcc/spill.C` function deliberately exceeds both table sizes.
For that input [recheck.py](recheck.py) requires more than half the
queries, writes and visits to reach the original GCC containers, both
with default and low garbage collection thresholds. On the Mac at
default thresholds the corresponding counts were 46,547 of 62,377,
33,581 of 55,208 and 35,834 of 41,978. The instrumented compiler
checks every decision against separate ordinary GCC tables.
The [stand-alone test](exercise.cc) also fills one group between an
outer lookup and its store, updates a spilled key and resets the table
before reusing those addresses. All three modes passed with
AddressSanitizer and UndefinedBehaviorSanitizer.

## Reproduce

Build in the [native research workspace](../../BUILD.md) with a new
directory for each image. Each trial keeps its own ThinLTO cache. Run
the speed test first. The [Qt fixture](../qtscreen/) fixes the nine input
files and records wall and CPU time, assembly, dependency and diagnostic
hashes. The optional `--private` argument points to extracted Qt private
headers if the sysroot does not contain them.

```sh
D=next/experiments/foldreuse
Q=next/experiments/qtscreen
for mode in base lean paired audit; do
  JOBS=2 bash "$D/build" "$WORK" "$OUT/$mode" "$mode"
done
python3 -B "$Q/run.py" "$OUT/paired/cc1plus" "$OUT/ab" --source "$QML" \
  --group all --switch foldreuse --rounds 4 --seed 162059
python3 -B "$Q/run.py" "$OUT/paired/cc1plus" "$OUT/aa" --source "$QML" \
  --group all --switch foldreuse --negative --rounds 4 --seed 162058
python3 -B "$Q/run.py" "$OUT/base/cc1plus" "$OUT/direct" --source "$QML" \
  --group all --trial "$OUT/lean/cc1plus" --rounds 4 --seed 162057
python3 -B "$D/audit.py" "$OUT/base/cc1plus" "$OUT/lean/cc1plus" \
  "$OUT/audit/cc1plus" "$OUT/check.json" --gcc "$GCC_SOURCE" --source "$QML" --stress
python3 -B "$D/freeze.py" "$GCC_SOURCE" "$OUT/cases.json.gz"
python3 -B "$D/recheck.py" "$OUT/check.json" --cases "$OUT/cases.json.gz" \
  --images "$OUT/base/cc1plus" "$OUT/lean/cc1plus" "$OUT/audit/cc1plus" \
  --timing "$OUT/direct/report.json"
python3 -B "$D/test_foldreuse.py"
python3 -B "$D/test_reports.py"
```

`$OUT` must already exist, its named children must be new and
`$GCC_SOURCE` points to an extracted GCC 16.2 tree with the testsuite.
To check a second machine with a smaller source tree, run `freeze.py`
on the complete tree first. Replace `--gcc "$GCC_SOURCE"` with
`--cases "$OUT/cases.json.gz"` in the audit. The audit verifies a pinned
digest before using any test input or flags.

The 210 GNU tests and 18 local examples are compile-only probes with
fixed options. DejaGnu directives are ignored. For inconsistent error
order the audit collects 32 new control runs and requires every complete
transcript to match a control byte for byte. `--stress` adds 20 tests with
low GGC thresholds, including a small source in strict and GNU dialects
from C++98 through C++26. Passing this subset cannot establish general
C++ conformance. The stand-alone exercise also runs under sanitizers with
`FOLDREUSE_TEST_FLAGS="-fsanitize=address,undefined -fno-sanitize-recover=all"`.

## Additional compiler comparisons

The [larger sample](broad_inputs.py) adds 2,048 different GNU test sources.
It selects substantial examples from language, template, lookup, inheritance,
initialization, extension and OpenMP tests, including invalid programs.
Each input has a fixed dialect and optimization level. No test program is
executed. The native runs before and after BOLT and the Mac cross-compiler
run each produced 1,508 successful compilations and 540 rejections. Within
each run all 2,048 statuses, emitted assembly files, dependencies and
diagnostics agreed. Every eighth case, 256 per run, also went through the
instrumented compiler. These are repeated checks of the same 2,048 inputs.

```sh
python3 -B "$D/broad_inputs.py" "$GCC_SOURCE" "$OUT/broad.json.gz" --prior "$OUT/cases.json.gz"
python3 -B "$D/broad.py" "$OUT/base/cc1plus" "$OUT/lean/cc1plus" \
  "$OUT/broad.json.gz" "$OUT/broad" --audit "$OUT/audit/cc1plus" --jobs 2
```

Use `--chunks 0` to try the first 256 cases. Repeating the command
without `--chunks` rechecks prior records and continues with missing chunks
when the image hashes and all settings match. A failed chunk remains in
the output directory and keeps the exit status nonzero. Use a fresh output
directory to rerun it. Parallelism applies only to correctness checks.

## По-русски

**При свёртке выражений компилятор сначала проверяет до четырёх записей
рядом в памяти.** Если места нет, он обращается к штатной таблице GCC.
Каждый режим свёртки использует собственный индекс. Между обходами
сбрасываются счётчики заполненности. При рекурсивном входе вложенный обход
получает отдельное множество. Вся память живёт внутри процесса компиляции
одного файла.

На x86-64 сравнивали две отдельно слинкованные версии оптимизированного
GCC 16.2 до BOLT. На девяти файлах Qt вариант с изменениями выиграл все
36 пар, медианное время уменьшилось на 2,15%. Полная чистая сборка модуля
с `-O0 -j6` заняла на 1,50% меньше времени по сумме двух пар. Контрольные
запуски заняли 11,8717 и 11,9098 с, экспериментальные — 11,6896 и
11,7351 с. Для оценки большого приложения двух пар мало.

Команды выше собирают четыре независимых варианта. `base` оставляет код GCC
без изменений, `lean` постоянно включает эксперимент, `paired` позволяет
сравнить оба режима в одном бинарнике. Вариант `audit` сверяет ответы
ускоренных таблиц с обычными и останавливается при расхождении. В измерения
скорости он не входит. Проверка сравнивает результат компиляции, ассемблер,
список зависимостей и сообщения диагностики. Дополнительный режим
`--stress` заметно увеличивает время проверки из-за частой сборки мусора.

На Linux x86-64 и на Mac arm64 с целью Linux x86-64 прошли по 257
сравнений. На каждом стенде 169 исходников скомпилировались и 88
получили ошибку. Все статусы, ассемблерные файлы и зависимости совпали.
На Linux диагностика сразу совпала побайтно в 253 случаях, на Mac в
254. В остальных случаях полный текст встретился в повторах штатного GCC.

Отдельный тест `igcc/spill.C` заполняет таблицы сверх их ёмкости.
`recheck.py` проверяет, что больше половины чтений, записей и посещений
действительно прошли через резервные контейнеры GCC в обоих режимах
сборки мусора. В отдельном тесте вложенная операция успевает заполнить
группу между поиском и записью. Тест проверяет обновление записи
в резервном контейнере и повторное использование адресов после очистки.

Ещё 2 048 исходников GNU прогнали отдельно, восемью порциями по 256.
На Linux до и после BOLT и на Mac результат совпал для всех 2 048
примеров в каждой серии, включая текст диагностики. В каждой серии
1 508 скомпилировались, 540 получили ошибки. На 256 из этих примеров
дополнительно сверили работу таблиц внутри компилятора.
Чтобы начать с одной порции, добавь `--chunks 0` к запуску `broad.py`. Повтори без этого флага,
чтобы продолжить. Число параллельных проверок задаёт `--jobs`.
