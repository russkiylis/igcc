# Reusing compiler state after interprocedural analysis

**Two edits took 6.920 s against 42.301 s for ordinary GCC, a 6.11× speedup.**
The initial build cost an extra 4.459 s. With setup and both edits the
total was 32.531 s against 63.454 s, a 1.95× speedup. Repeating these
same two revisions in both orders gave 6.14× on warm builds. All runs
cover one object file on one machine. [По-русски](#по-русски)

The input was Qt Creator 16.0.1 `src/plugins/lua/bindings/settings.cpp`,
GCC 16.2 on Linux x86-64, `-O0`, without a precompiled header. A is the
original. B changes `i <= options.size()` to `i < options.size()` on line
403. C also changes the return on line 512 from `TriState::Default` to
`TriState::Enabled`. Each edit starts independently from A.

### Tracking exception labels

| Stage | With exception tracking, s | Fresh GCC, s |
|---|---:|---:|
| Build plugin and check compiler | 1.018 | — |
| A with both checkpoints | 24.594 | 21.153 |
| Setup including A | **25.611** | **21.153** |
| B | 3.448 | 21.128 |
| C | 3.472 | 21.172 |
| B + C | **6.920** | **42.301** |
| Setup + B + C | **32.531** | **63.454** |

GCC numbers exception call sites across functions. Skipping one
function can shift the labels of later functions. We recorded each
counter change in A and matched all 7,604 sites to start and end labels
in the same function. The first attempt still failed the suffix check.
An offline inspection found one deferred DWARF reference used only by
skipped functions. GCC emits the pooled references at the end of the
file. Among the functions with paired exception labels, the revised
selector regenerates the first user of each reference and all functions
containing local `.LDFCM` labels.

In [the verified run](../../results/eh-amd64.json), B and C each
regenerated the first 901 functions and 635 later functions, skipping
29,170 of 30,706. The previous run regenerated 2,716 later functions.
The runner compared every regenerated suffix body, all 29,805 gaps and
the complete assembly, object, dependency output, diagnostics and exit
status. Automatic fallback remains mandatory on any difference. The
experiment with independent controls took 159.064 s. The timing table
separates those controls from the candidate and uses unrounded totals.

The paused compiler reported 1,691,668 KiB resident before A. Keeping
the process and the 135,217,823-byte snapshot for a single file limits
how many files can use this method simultaneously. Physical memory usage
of all processes and speed on a complete project are separate questions.

### The same revisions in both orders

The [second trial](../../results/eh-repeat-amd64.json) used a fresh A
and compiled B, C, C, B from it. These are **two distinct revisions,
each measured twice**. In each pair the candidate ran first once and
the fresh control ran first once. No timings from the previous trial
enter this table.

| Revision | First to run | Candidate, s | Fresh GCC, s |
|---|---|---:|---:|
| B | Candidate | 3.452 | 21.213 |
| C | Fresh GCC | 3.461 | 21.164 |
| C | Candidate | 3.441 | 21.130 |
| B | Fresh GCC | 3.435 | 21.151 |
| Four warm builds | | **13.789** | **84.658** |
| Setup including A | | 25.557 | 21.182 |
| Entire cycle | | **39.346** | **105.840** |

The warm speed ratio was 6.14×. Including the one-time setup gave 2.69×.
The complete validation session took 246.799 s. Every run required
fresh controls, including a separate assembly comparison. The time
spent on those independent controls is outside the candidate timings.
The public audit used the saved controls, so its `rerun` field is zero.
To take both orders, pass `--rounds 2` to the trial script.

### Eight and nine changed lines

In a [separate run](../../results/batch-amd64.json) on the same x86-64
host, B inverted eight string comparisons in a single function.
C included those same eight changes and a change to a loop in a second
function. Both warm builds started from A. Each changed comparison
had its own C++ and GIMPLE checks.

| Revision | Functions changed | Candidate, s | Fresh GCC, s |
|---|---:|---:|---:|
| A with setup | | 25.673 | 21.124 |
| B, eight lines | 1 | 3.281 | 21.152 |
| C, nine lines | 2 | 3.431 | 21.176 |
| Both warm builds | | **6.711** | **42.328** |
| Entire cycle | | **32.385** | **63.452** |

The two warm builds together were 6.31× faster. Including setup gave
1.96×. The full validation session took 158.922 s. Candidate times exclude
the independent GCC runs for object, assembly and dependency comparison.
These two builds cover nine distinct lines in one translation unit.
They give no estimate for nine separate saves or nine different files.

The [indexed GNU assembler trial](../QT_MANY.md) uses the same two edits
to measure assembly separately. The two timings overlap in this pipeline.

For B the compiler processed 566 functions in order, regenerated 649 more
and skipped 29,491. For C the corresponding counts were 901, 635 and 29,170.
The separate executable smoke test accepted the eight changes in one
function. It forced a fresh compile for changes crossing two functions
and for a separate overload of `operator!=`. All three executables returned
the expected values. To reproduce the batch, add `--bool-batch` to smoke
and `--bool-line 101 --bool-count 8` to the exception tracking trial below.

### Overlapping assembly and verification

| Stage | Streamed build, s | Fresh GCC, s |
|---|---:|---:|
| Build plugin and check compiler | 1.008 | — |
| A with both checkpoints | 24.555 | 21.202 |
| Setup including A | **25.563** | **21.202** |
| B | 4.985 | 21.199 |
| C | 4.990 | 21.162 |
| B + C | **9.975** | **42.360** |
| Setup + B + C | **35.539** | **63.562** |

In [this run](../../results/stream-amd64.json), the assembler received
all 80,222,815 bytes of A while GCC was still producing and checking
its output. The 11.145 s of assembler time includes waiting for input.
Of that time, 10.359 s overlapped compilation and reading, and a further
0.741 s overlapped selection of reusable functions. Totals use nanoseconds
before rounding and count each overlap once.

Each edit recompiled the first 901 functions. Of the 29,805 remaining
functions, 2,716 still needed code generation. The experiment could
skip 27,089 and checked every intervening gap. It also started the
inspector during analysis and ran the input checks alongside the typed
probe. Several options changed together, so this comparison cannot
isolate the contribution of each one. Fresh controls remained mandatory.
The complete trial including those controls took 162.164 s.

### A second parser for checking edits

With `--prefix-probe` the main process and an independent checker both
stop after the same 1,203,094 header tokens. A child of the first process
continues through interprocedural analysis and remains available for
backend replay. A new child of the checker parses each edited file from
the same header boundary. The two parents must agree on token count,
include search hits, misses, directory count and total path bytes.
No identifier numbers are adjusted.

| Stage | Saved parser, s | Fresh GCC, s |
|---|---:|---:|
| Build plugin and check compiler | 1.008 | — |
| A including both checkpoints | 26.979 | 21.114 |
| Setup including A | **27.987** | **21.114** |
| B | 5.879 | 21.083 |
| C | 5.887 | 21.089 |
| B + C | **11.765** | **42.172** |
| Setup + B + C | **39.752** | **63.286** |

The checker took 1.387 s to start and then 0.463 s and 0.486 s to verify
the typed changes. Backend work took 4.402 s and 4.388 s. The two parser
parents reported 385,488 and 385,496 KiB resident. The process paused
before code generation reported 1,691,828 KiB. These processes can share
pages after a fork, so the sum would overstate physical usage. The
complete experiment with independent controls took 166.028 s.

### Fresh parser for every check

The [first run](../../results/late-amd64.json) used a fresh C++ parser for
each edit. The two edits were 2.93× faster and the whole sequence 1.56×.
The initial build including the plugin cost an extra 5.046 s.

| Stage | Fresh parser, s | Fresh GCC, s |
|---|---:|---:|
| Build plugin and check compiler | 1.096 | — |
| A including the live checkpoint | 25.048 | 21.098 |
| Setup including A | **26.144** | **21.098** |
| B | 7.196 | 21.103 |
| C | 7.205 | 21.106 |
| B + C | **14.401** | **42.209** |
| Setup + B + C | **40.545** | **63.306** |

Each cell rounds an unrounded sum to milliseconds. The experiment ran B
before its control and C after its control. There is one observation per
revision. Fresh verification ran separately and was mandatory. **The
first research run took 166.726 s**, including setup of the fixture
and the independent controls. The candidate column includes its own input,
state and output checks. It excludes the time spent compiling each revision
again with ordinary GCC to establish byte equality.

### Timing with a fresh parser for each check

In an earlier [parser experiment](../../README.md) GCC still spent most
of its time before generating the first function. Here the compiler stays
alive at the first `expand` gate after processing C++ and running
interprocedural analysis. Reaching the gate took 11.566 s, already included
in A. The paused process reported 1,683,016 KiB resident. The verified
in-memory copy of A held another 135,217,769 bytes of payload in the
runner. Neither figure measures peak memory for the process tree.

A new child starts from that checkpoint for each accepted revision. A
separate fresh C++ parse confirms the proposed change before the child
changes a GIMPLE statement. The compiler checks the remainder of the
translation unit through the last function.

| Included in candidate time | B, s | C, s |
|---|---:|---:|
| Input and state checks before replay | 0.366 | 0.368 |
| Fresh typed C++ probe | 1.744 | 1.768 |
| Child running the backend | 4.437 | 4.425 |
| Assembly of the candidate, overlapping the child | 1.990 | 1.992 |
| Checks after replay | 0.455 | 0.452 |

These stages overlap and omit smaller costs such as joining output. In
each edit GCC generated the first 901 functions. Of the 29,805 remaining
functions it regenerated 3,548 and skipped 26,257. The runner checked
every regenerated suffix body and every interval between bodies. It then
compared assembly, object, dependencies, diagnostics and status with fresh
controls. Both edits passed.

### Limits and refusal

Only **5 of 20 candidate sites** had the required unambiguous mapping in
the runs above. The two tested changes exercise an integral comparison and a
return of a named object already read by the function. The code checks
the owner, source position, declaration and emitted statement. It rejects
ambiguous mappings, visible copies in another owner, clones, constexpr
and forced inlining. The default route accepts one edit per function. The
smoke test checks a normal edit and four cases where an old value could
survive in a caller. It links and executes the outputs, including the
ordinary fallback.

The mapping and GIMPLE dumps alone cannot prove equivalence. Examples
from [the earlier function study](../../../../../functions/) show why.
Any refusal or difference invalidates the candidate. The runner starts
ordinary GCC again and reports the refusal separately. This prototype
requires a live process, private temporary files and fresh controls. It
has no user-facing compiler switch or installed cache.

### Extending the catalog to 58 sites

The [C++20 equality trial](../../results/bool-amd64.json) identified 53
additional sites with an unambiguous call, Boolean copy and branch. This
brought the catalog to **58 of 73 candidates** on the original file.
The fresh controls below exercised **one** of those new sites. The other
52 still need independent edits and object comparisons.

On line 101 B changed `key == "settingsKey"` to `key != "settingsKey"`.
C combined that change with the loop edit on line 403. This trial started
a fresh parser for each check. It used different edits from the runs
above.

| Stage | Equality trial, s | Fresh GCC, s |
|---|---:|---:|
| A including plugin and preparation | 26.184 | 21.079 |
| B, equality | 7.069 | 21.075 |
| C, equality and loop | 7.165 | 21.165 |
| B + C | **14.234** | **42.241** |
| Setup + B + C | **40.418** | **63.319** |

Direct GCC took 2.97 times as long for the two edits.
Including setup the speedup was 1.57×. The research
run including all controls took 166.634 s. B needed the first 566
functions, then regenerated 3,611 and skipped 26,529. C needed 901,
regenerated 3,548 and skipped 26,257. Both matched the entire ordinary
assembly, object and dependencies, with the same diagnostics and status.

In the eight small programs, two edits qualified for replay and six ran
ordinary GCC. One defined a separate `operator!=` whose result deliberately
differs from negating `operator==`. Its original equality had a valid
mapping. Only parsing the new source revealed the different overload.
The original positive fixture also exposed a useful refusal. With PIE
GCC could prove the local equality function could never throw and remove
the intermediate copy. The positive fixture now has a real throwing path
for a null argument. The missing-copy case remains a negative test.

### Reproduce and audit

For a local check of the published numbers, run the following from the
repository root. No compiler or private inputs are required.

~~~sh
d=next/experiments/asmcache/prepared/live
python3 -B -Werror "$d/verify_results.py"
~~~

The verifier checks the SHA-256 and arithmetic of the reports for
[a fresh parser](../../results/late-amd64.json),
[a saved parser](../../results/prefix-amd64.json),
[the equality edit](../../results/bool-amd64.json),
[overlapping checks](../../results/stream-amd64.json) and
[exception tracking](../../results/eh-amd64.json), including
[both orders](../../results/eh-repeat-amd64.json), and the
[eight-comparison trial](../../results/batch-amd64.json). The public files contain
no source, objects or compiler output. The private audit checked the saved
A, regenerated both selectors and checked control receipts. Its
`rerun = 0` indicates that the audit used the existing fresh controls.

On the isolated Linux rig, use the [combined compiler](../../README.md#fresh-measurement)
and a new directory for each trial. Record the private report hash immediately.
Supply the recorded value as `trusted_sha` for a later audit.

~~~sh
d=next/experiments/asmcache/prepared/live/one
image=/work/parser-trace/cc1plus
python3 -B -Werror "$d/late/smoke.py" "$image" /work --prefix-probe
python3 -B -Werror "$d/late/trial.py" /work/ide.tar.gz "$image" /work/late --prefix-probe
sha256sum /work/late/late.json
python3 -B -Werror "$d/publish.py" /work/ide.tar.gz "$image" \
  --run /work/late "$trusted_sha" --compact --out /work/late-numbers.json
~~~

Add `--repeat` to the audit for another complete trial with independent
controls. Omit `--prefix-probe` on smoke and trial to measure the fresh
parser version in another directory.

For the streamed run, pass `--prefix-probe --parallel-setup` to both
scripts and add `--parallel-checks --stream-first --drop-reads` to
`trial.py`. Leave `--eh-counter` off. Choose a new report directory.

For exception tracking, use the same streamed settings with an image
built by `JOBS=2 bash "$d/build" /work /work/angle-next /work/eh --eh-counter`.
Set `image=/work/eh/cc1plus` and add `--eh-counter` to smoke and trial.

### Additional experiments

These options belong to the private scripts. Each trial uses a new
directory and the same fresh control policy.

* `smoke.py --bool-calls` and `trial.py --bool-line 101` exercise a
  different edit. B changes a string comparison from `==` to `!=`.
  C keeps the new comparison and adds the loop change. The C++20 probe
  must see a logical negation of the **same** equality function with the
  same reference parameter and narrow literal. The original call must
  feed just one Boolean copy used only by the branch. An independent
  inequality overload, proxy return, macro substitution or missing copy
  invalidates this path. A position in the catalog still needs the edited
  C++ check and a complete independent build.
* `trial.py --parallel-checks` runs the header scan and snapshot comparison
  alongside the typed probe. Both checks must pass before the runner
  requests backend work. After replay it repeats both checks alongside
  the comparison of generated functions and gaps. A shared interval is
  counted once even when both checks run at the same time.
* `smoke.py --bool-batch` tries eight independent comparisons in one
  function. It also tests a change spanning two owners and an unrelated
  inequality overload. With `trial.py --bool-line 101 --bool-count 8
  --parallel-checks`, B changes eight comparisons on lines 101–122.
  C adds the loop edit in a different function. Each line needs its own
  C++ and GIMPLE evidence, a unique position and the same reference
  parameter and operator. Only the final assembly range is shared.
  The report distinguishes changed lines (`sites`) from changed bodies
  (`functions`). A batch cannot establish the result of each edit alone.
* With `--prefix-probe --parallel-setup`, smoke and trial start the
  checker while the main worker processes C++. The measured overlap
  cannot exceed the time from the first header boundary to the first
  `expand`. Both parser sessions must be ready before A runs.
* `trial.py --stream-first` sends A to a private assembler as GCC writes
  the file. A temporary end of file only pauses the reader. On completion
  the runner compares every byte sent with the final assembly and still
  checks both assembly and object against fresh GCC. Any warning, timeout,
  file replacement or mismatch rejects the trial. The assembler clock
  includes waiting for GCC. The report separates its overlap with
  compilation and reading from its overlap with deriving the selector.
* `--eh-counter` on smoke and trial requires a compiler built with the
  [additional exception counter](../counter.py). The recording compares
  per-function counter movements with paired DWARF exception labels.
  The first version was rejected on B. An [offline check](../eh_diagnose.py)
  found a deferred DWARF reference used only in skipped functions.
  The revised selector keeps the first user of each such reference.
  Trial also accepts `--drop-reads` for functions that only read an
  already emitted constant. The complete byte checks still apply.

### Sharing the header parser

The main compiler normally keeps its original header process parked.
The independent inspector can keep a second copy of that state.
`--shared-header` forks both roles from the first header process.
The main child stops after interprocedural analysis. Each probe gets a
new child that reads the edited source and writes assembly to a private
file in memory. The parent
waits for each child and rejects stale inputs or a broken exchange.
No compiler remains running between trials.

Use a separate image and a fresh directory on the isolated Linux rig.
The order of the two build options below matters.

~~~sh
JOBS=2 bash "$d/build" /work /work/angle-next /work/shared --eh-counter --shared-header
image=/work/shared/cc1plus
python3 -B -Werror "$d/late/smoke.py" "$image" /work --shared-header --eh-counter
python3 -B -Werror "$d/late/trial.py" /work/ide.tar.gz "$image" /work/late-shared \
  --shared-header --parent-memory --eh-counter --drop-reads --parallel-checks --stream-first
~~~

For comparison, keep the same image and use `--prefix-probe --parallel-setup`
in place of `--shared-header` for smoke and trial. Choose a different output
directory. The modes are mutually exclusive. `--parent-memory` samples Linux
`smaps_rollup` just before A, covering two parked compilers in shared mode
or three in the other mode. PSS divides shared pages among their owners.
RSS counts shared pages in each process. Private pages combine clean and
dirty private pages. This one sample excludes the driver, test runner and
peak memory during compilation.

### Investigating a refusal

If a trial declines after selecting the workload, it discards the result
and attempts an ordinary build of that revision. When the test directory
is writable, the script records the stage, numeric counters and outcome
of the ordinary build in `declined.json`. It never treats this file as an
accepted timing report. For example, run

~~~sh
python3 -B -Werror "$d/../refusal.py" /work/late-shared/declined.json
~~~

When control assembly differs, `difference_offset` is the first differing
byte, counted from zero. `difference_region` classifies that position in
the candidate as 1 before the first edited function, 2 inside an edited
function, 3 outside one but still before the checkpoint, or 4 from the
checkpoint onward. For region 2, `changed_body` gives the frame number
and `body_offset` the byte within it. Earlier checks can instead report
the first changed frame or gap. A missing field means the test could
not establish that fact. The file contains no expressions, filenames,
diagnostic strings, object bytes or assembly.

Even if rejection happened before replay, the runner can compare the
ordinary assembly with the verified A still in memory. An exact count
in `ordinary_bodies` requires stable symbols, matching function boundaries
and byte equality everywhere else. `ordinary_covered = 0` leaves the count
unknown. `ordinary_offset` and `ordinary_body_offset` then locate the first
difference when possible, relative to A. This optional scan happens only
after an ordinary fallback succeeds. It never licenses reuse.

## По-русски

**Две правки заняли 6,920 с вместо 42,301 с у обычного GCC. Ускорение
составило 6,11×.** Первый запуск подорожал на 4,459 с. С учётом подготовки
и обеих правок весь цикл занял 32,531 с вместо 63,454 с, или 1,95×.
При повторе двух тех же редакций в разном порядке получили 6,14×
на тёплых сборках. Все опыты проведены на одном стенде с одним объектным файлом.

Из Qt Creator 16.0.1 взяли `src/plugins/lua/bindings/settings.cpp`.
Использовали GCC 16.2 на Linux x86-64, `-O0`, без PCH. A — исходный файл.
В B на строке 403 заменили `i <= options.size()` на `i < options.size()`.
В C к этой правке добавили замену `TriState::Default` на
`TriState::Enabled` в возврате на строке 512. Обе версии собрали из
одного состояния A независимо друг от друга.

### Учёт меток исключений

| Этап | С учётом исключений, с | Обычный GCC, с |
|---|---:|---:|
| Сборка плагина и проверка компилятора | 1,018 | — |
| A с двумя контрольными точками | 24,594 | 21,153 |
| Вся подготовка с A | **25,611** | **21,153** |
| B | 3,448 | 21,128 |
| C | 3,472 | 21,172 |
| B + C | **6,920** | **42,301** |
| Подготовка + B + C | **32,531** | **63,454** |

У GCC общий счётчик участков кода, из которых может вылететь исключение.
Пропуск одной функции может сдвинуть метки в следующих. Для сборки A
записали каждое изменение счётчика и сверили все 7 604 участка с парами
меток внутри соответствующих функций. Первый вариант всё равно не прошёл
проверку остатка файла. В сохранённой A нашли ссылку DWARF, которую
использовали только пропущенные функции. Такие ссылки GCC собирает
вместе и выводит в конце файла. Среди функций с парными метками исключений
теперь заново генерируем первую функцию с каждой такой ссылкой и все
функции с локальными метками `.LDFCM`.

В [проверенном опыте](../../results/eh-amd64.json) обе правки заново
прошли первые 901 функцию и ещё 635 после контрольной точки. Генерацию
кода удалось пропустить для 29 170 из 30 706 функций. В предыдущем
опыте после контрольной точки требовалось 2 716 функций. Сверили каждое
заново полученное тело в этой части файла, все 29 805 промежутков,
полный ассемблер, объект, зависимости, диагностику и код завершения.
При расхождении скрипт запускает обычную сборку. С независимыми
контрольными сборками весь опыт занял 159,064 с. В таблице их время
отделено от времени кандидата. Итоги посчитаны до округления.

Перед A приостановленный компилятор занимал 1 691 668 КиБ резидентной
памяти. Для одного файла нужен этот процесс и снимок на 135 217 823 байта.
Поэтому для множества файлов одновременно такой режим дорог. Отдельно
нужно измерить фактический расход памяти всей группы процессов и
скорость сборки проекта целиком.

Для повтора собери отдельный образ командой
`JOBS=2 bash "$d/build" /work /work/angle-next /work/eh --eh-counter`.
Укажи `image=/work/eh/cc1plus`. К ключам опыта с параллельной работой
ассемблера добавь
`--eh-counter` и для малого теста, и для основного замера.

### Те же редакции в двух порядках

Во [втором опыте](../../results/eh-repeat-amd64.json) заново собрали A,
затем из этого состояния по очереди получили B, C, C, B. Это **две
разные редакции, по два замера каждой**. Для каждой редакции один раз
первым запускали кандидата, другой раз обычный GCC. В таблицу входят
только замеры второго опыта.

| Редакция | Кто шёл первым | Кандидат, с | Обычный GCC, с |
|---|---|---:|---:|
| B | Кандидат | 3,452 | 21,213 |
| C | Обычный GCC | 3,461 | 21,164 |
| C | Кандидат | 3,441 | 21,130 |
| B | Обычный GCC | 3,435 | 21,151 |
| Четыре тёплые сборки | | **13,789** | **84,658** |
| Подготовка с A | | 25,557 | 21,182 |
| Весь цикл | | **39,346** | **105,840** |

Тёплые сборки ускорились в 6,14 раза. С разовой подготовкой получилось
2,69 раза. Весь сеанс проверки занял 246,799 с. Для каждого замера
обязательны свежие контрольные сборки, включая отдельную проверку
ассемблера. Их длительность не входит во время кандидата. При выгрузке
чисел использованы уже полученные результаты сверки, поэтому параметр
`rerun` равен нулю. Чтобы проверить оба порядка, добавь к основной
команде замера `--rounds 2`.

### Изменения в восьми и девяти строках

В [отдельном опыте](../../results/batch-amd64.json) на том же стенде x86-64
для B поменяли восемь сравнений строк с `==` на `!=` в одной функции.
В C сохранили те же восемь правок и изменили условие цикла во второй
функции. Обе редакции собирали из состояния A. Каждое сравнение отдельно
проверяли в C++ и во внутреннем представлении GCC, GIMPLE.

| Редакция | Затронуто функций | Кандидат, с | Обычный GCC, с |
|---|---:|---:|---:|
| A с подготовкой | | 25,673 | 21,124 |
| B, восемь строк | 1 | 3,281 | 21,152 |
| C, девять строк | 2 | 3,431 | 21,176 |
| Две тёплые сборки | | **6,711** | **42,328** |
| Весь цикл | | **32,385** | **63,452** |

На двух тёплых сборках вместе получили ускорение в 6,31 раза. С подготовкой
вышло 1,96 раза. Весь сеанс проверки занял 158,922 с. Во время кандидата
не входят независимые запуски GCC для сверки объекта, ассемблера и
зависимостей. Две сборки покрывают девять разных строк в одной единице
трансляции. По этому опыту нельзя оценить девять отдельных сохранений
или изменения в девяти файлах.

В [отдельном опыте с индексом для GNU as](../QT_MANY.md#по-русски)
на тех же правках измерили время ассемблирования. Здесь ассемблер
и компилятор уже работают параллельно.

Для B компилятор по порядку прошёл 566 функций, заново сгенерировал
ещё 649 и пропустил 29 491. Для C эти числа составили 901, 635 и 29 170.
В малом тесте с запуском программ восемь замен в одной функции прошли
отбор. Для сравнений в двух функциях и отдельной перегрузки `operator!=`
понадобилась полная пересборка. Все три программы вернули ожидаемые
значения. Для повтора добавь `--bool-batch` к малому тесту и
`--bool-line 101 --bool-count 8` к замеру с учётом исключений.

### Параллельная работа ассемблера и проверок

| Этап | С передачей данных по мере готовности, с | Обычный GCC, с |
|---|---:|---:|
| Сборка плагина и проверка компилятора | 1,008 | — |
| A с двумя контрольными точками | 24,555 | 21,202 |
| Вся подготовка с A | **25,563** | **21,202** |
| B | 4,985 | 21,199 |
| C | 4,990 | 21,162 |
| B + C | **9,975** | **42,360** |
| Подготовка + B + C | **35,539** | **63,562** |

В [этом опыте](../../results/stream-amd64.json) ассемблер получил
80 222 815 байт первой сборки по мере готовности. Из 11,145 с его
работы вместе с ожиданием данных 10,359 с совпали с компиляцией и
чтением, ещё 0,741 с с выбором функций. При подсчёте итогов общее
время учитывается один раз. Округление идёт в самом конце.

В обеих правках первые 901 функцию собрали заново. Из следующих 29 805
функций для 2 716 пришлось снова сгенерировать код. Для 27 089 этот
этап удалось пропустить. Все промежутки между функциями проверили.
Отдельный парсер запускали во время анализа, входные файлы проверяли
параллельно с типами изменённых выражений. Одновременно изменилось
несколько параметров, поэтому вклад каждого в отдельности неизвестен.
Весь опыт с обязательными контрольными сборками занял 162,164 с.

Для повтора передай обоим скриптам `--prefix-probe --parallel-setup`,
для `trial.py` добавь `--parallel-checks --stream-first --drop-reads`.
Оставь `--eh-counter` выключенным и выбери новый каталог отчёта.

### Отдельный парсер для проверки правок

С ключом `--prefix-probe` основной процесс и независимая проверка
останавливаются после одних и тех же 1 203 094 токенов заголовков.
Дочерний процесс первого парсера доходит до конца межпроцедурного
анализа и ждёт запросов на генерацию кода. Для каждой правки второй
парсер создаёт новый процесс, который начинает разбор с той же границы.
Сверяем число токенов, успешных поисков и промахов, количество каталогов
и суммарную длину путей у обоих парсеров.
Номера внутренних идентификаторов оставляем как есть.

| Этап | Сохранённый парсер, с | Обычный GCC, с |
|---|---:|---:|
| Сборка плагина и проверка компилятора | 1,008 | — |
| A с подготовкой обоих процессов | 26,979 | 21,114 |
| Подготовка вместе с A | **27,987** | **21,114** |
| B | 5,879 | 21,083 |
| C | 5,887 | 21,089 |
| B + C | **11,765** | **42,172** |
| Подготовка + B + C | **39,752** | **63,286** |

Запуск парсера для проверки занял 1,387 с, сами проверки — 0,463 и
0,486 с. Генерация кода заняла 4,402 и 4,388 с. Два парсера показали
385 488 и 385 496 КиБ резидентной памяти, процесс перед генерацией кода
показал 1 691 828 КиБ. После разветвления процессов часть страниц остаётся
общей, поэтому простое сложение завысит расход физической памяти.
Весь опыт с контрольными сборками занял 166,028 с.

### Новый парсер при каждой проверке

В [первом опыте](../../results/late-amd64.json) каждую правку проверял
заново запущенный парсер. Правки ускорились в 2,93 раза, весь цикл
в 1,56 раза. Первая сборка с плагином стоила на 5,046 с больше.

| Этап | Новый парсер, с | Обычный GCC, с |
|---|---:|---:|
| Сборка плагина и проверка компилятора | 1,096 | — |
| A вместе с сохранением состояния | 25,048 | 21,098 |
| Подготовка вместе с A | **26,144** | **21,098** |
| B | 7,196 | 21,103 |
| C | 7,205 | 21,106 |
| B + C | **14,401** | **42,209** |
| Подготовка + B + C | **40,545** | **63,306** |

Сначала складываем наносекунды, затем округляем. Для B сначала запустили
эксперимент, для C первым шёл обычный GCC. Собственные проверки входов,
состояния и результата включены в экспериментальное время. Дополнительно
каждую версию полностью компилировали обычным GCC и сверяли байты.
**Первый исследовательский запуск занял 166,726 с** вместе с подготовкой
тестового проекта и этими обязательными контрольными сборками.

### Замеры с новым парсером для каждой проверки

В [предыдущем опыте с парсером](../../README.md) GCC тратил основное
время до генерации первой функции. Здесь процесс остаётся живым после
разбора C++ и межпроцедурного анализа, прямо перед первым проходом
`expand`. До этой точки он дошёл за 11,566 с. Они уже входят в стоимость A.
Резидентная память остановленного процесса составила 1 683 016 КиБ.
Отдельно в программе проверки хранилось 135 217 769 байт данных A.
Пиковый расход памяти всех процессов вместе пока неизвестен.

Для каждой правки запускается дочерний процесс из этого состояния.
Отдельный свежий разбор C++ подтверждает типы и смысл изменения перед
правкой внутреннего представления GCC. Дальше компилятор проходит до
самой последней функции.

| Часть измеренного времени | B, с | C, с |
|---|---:|---:|
| Проверки входов и состояния до запуска | 0,366 | 0,368 |
| Новый разбор C++ для проверки правки | 1,744 | 1,768 |
| Генерация кода в дочернем процессе | 4,437 | 4,425 |
| Ассемблер, параллельно дочернему процессу | 1,990 | 1,992 |
| Проверки после запуска | 0,455 | 0,452 |

Этапы перекрываются. Мелкие расходы, в том числе склейка результата,
остались за пределами этой разбивки. В обеих версиях GCC заново
сгенерировал первые 901 функцию. Из оставшихся 29 805 функций пришлось
повторно обработать 3 548, удалось пропустить 26 257. Проверили все заново
сгенерированные тела в этой части файла и все промежутки между функциями.
Ассемблерный текст, объектный файл, зависимости, диагностика и код
завершения совпали со свежим GCC для обеих правок.

### Границы применимости

В опытах выше однозначная связь между исходным кодом и внутренними
командами нашлась только **в 5 из 20 мест**. Менялись целочисленное сравнение и
возврат именованного объекта, который функция уже читает. Проверяем
функцию, координаты, объявление и сгенерированную команду. При
неоднозначности, найденной копии в другой функции, клонировании,
`constexpr` и принудительном встраивании отказываемся от ускорения.
Базовый режим допускает одну правку на функцию. Малый тест собирает
и запускает программы для одной допустимой правки и четырёх ситуаций,
когда старое значение могло остаться в вызывающем коде.

Совпадение координат и распечаток GIMPLE само по себе ничего не гарантирует.
Есть [контрпримеры](../../../../../functions/). При отказе или расхождении
кандидат отбрасывается, программа заново запускает обычный GCC и отдельно
фиксирует отказ. Сейчас для опыта нужны живой процесс, закрытый временный
каталог и свежие контрольные сборки. Установленной опции компилятора пока нет.

### Расширение таблицы до 58 позиций

В [опыте со сравнением строк C++20](../../results/bool-amd64.json) нашлось
ещё 53 места, где можно однозначно связать вызов функции, копию bool и
условный переход. Всего в таблицу попали **58 из 73 кандидатов** исходного
файла. В двух контрольных сборках проверили **одно** из новых мест.
Для остальных 52 ещё нужны отдельные правки и сверка объектов.

В B на строке 101 заменили `key == "settingsKey"` на `key != "settingsKey"`.
В C добавили к этой замене правку цикла на строке 403. Для каждой проверки
парсер запускался заново. Набор правок здесь отличается от опытов выше.

| Этап | Опыт со сравнением, с | Обычный GCC, с |
|---|---:|---:|
| A с плагином и подготовкой | 26,184 | 21,079 |
| B, сравнение | 7,069 | 21,075 |
| C, сравнение и цикл | 7,165 | 21,165 |
| B + C | **14,234** | **42,241** |
| Подготовка + B + C | **40,418** | **63,319** |

Ускорение двух правок составило 2,97×, с учётом первой сборки — 1,57×.
Весь опыт с контролями занял 166,634 с. Для B обработали первые 566
функций, затем сгенерировали заново 3 611 и пропустили 26 529. Для C
соответствующие числа составили 901, 3 548 и 26 257. В обоих случаях
целиком совпали ассемблерный текст, объектный файл, зависимости,
диагностика и код завершения.

В восьми малых программах прошли две ускоренные правки и шесть возвратов
к обычному GCC. В одном случае специально определили `operator!=`, который
даёт другой ответ, чем отрицание результата `operator==`. Исходный вызов
прошёл отбор. Обнаружить иную перегрузку помог разбор изменённого кода.
Первый вариант положительного теста выявил ещё один повод для отказа.
С PIE компилятор смог доказать, что локальная функция сравнения никогда
не бросает исключений, и убрал промежуточную копию. В положительный
пример добавили ветку с исключением для нулевого аргумента. Случай без
копии сохранили как отдельный отрицательный тест.

### Проверка чисел

Команды выше проверяют числа для [нового](../../results/late-amd64.json)
и [сохранённого](../../results/prefix-amd64.json) парсера без исходников
или компилятора. На закрытом стенде отдельно проверили
снимок A, повторно построили оба варианта отбора функций и сверили
результаты контрольных сборок. Значение `rerun = 0` означает, что при
аудите использовали уже сделанные контрольные сборки. Ключ `--repeat`
запускает весь цикл заново. Чтобы проверить вариант с новым парсером,
убери `--prefix-probe` у малого теста и основного запуска. Для нового
опыта используй отдельный каталог.

### Дополнительные опыты

Это ключи исследовательских скриптов. Для каждого опыта нужен новый
каталог. Во всех режимах обязательны свежие контрольные сборки.

* `smoke.py --bool-calls` и `trial.py --bool-line 101` проверяют другую
  правку. В B сравнение строки меняется с `==` на `!=`. В C к нему
  добавляется правка цикла. Парсер C++20 должен подтвердить отрицание
  результата **той же** функции равенства с тем же ссылочным параметром
  и строковым литералом. Результат вызова должен попадать только в одну
  копию bool, которую читает лишь условие перехода. Если выбрана другая
  перегрузка, получен объект вместо bool, сработала подстановка макроса
  или пропала копия, ускорение отклоняется. Наличие позиции в таблице
  ещё не подтверждает допустимость правки.
* С `trial.py --parallel-checks` проверка заголовков и сверка снимка идут
  одновременно с разбором правки. Генерация кода начинается только
  после успешного завершения всех трёх проверок. Затем заголовки и снимок
  сверяются снова, параллельно проверке функций и промежутков. Общее
  время двух проверок учитывается один раз.
* Ключ `smoke.py --bool-batch` проверяет восемь сравнений в одной функции.
  Отдельно проверяются отказ для двух разных функций и отказ при выборе
  собственной перегрузки неравенства. С `trial.py --bool-line 101
  --bool-count 8 --parallel-checks` версия B меняет восемь сравнений на
  строках 101–122. В C добавляется правка цикла в другой функции.
  Каждая строка требует собственного подтверждения в C++ и GIMPLE,
  уникальной позиции, того же ссылочного параметра и оператора. Общим
  остаётся только диапазон ассемблера. Отчёт разделяет число изменённых
  строк (`sites`) и тел функций (`functions`). Проверка группы не доказывает
  результат каждой отдельной правки.
* С `--prefix-probe --parallel-setup` оба скрипта запускают проверяющий
  парсер, пока основной процесс разбирает C++. Перекрытие ограничено
  временем между границей заголовков и первым проходом `expand`.
  Для запуска A обязательно дождаться обоих процессов.
* С `trial.py --stream-first` ассемблер получает A по мере записи файла.
  Если данные временно закончились, читатель ждёт продолжения. После
  завершения GCC скрипт сверяет каждый переданный байт с готовым файлом,
  затем проверяет ассемблер и объект свежими запусками GCC. Предупреждение,
  истечение времени, подмена файла или несовпадение отменяют результат.
  Во время работы ассемблера входит ожидание GCC. Отчёт отдельно считает
  его пересечение с компиляцией и чтением, затем с отбором функций.
* Ключ `--eh-counter` у обоих скриптов требует компилятора с
  [дополнительным счётчиком исключений](../counter.py). Для каждой
  функции проверяем изменение счётчика по парным меткам DWARF.
  Первый вариант отклонили на B. [Проверка сохранённой A](../eh_diagnose.py)
  нашла ссылку DWARF, которую использовали только пропущенные функции.
  Теперь первую функцию с каждой такой ссылкой собираем заново.
  Ключ `--drop-reads` у `trial.py` позволяет пропускать функции, которые
  только читают уже выведенную константу. Все побайтовые проверки остаются.

### Один общий парсер заголовков

После разбора заголовков основной компилятор сохраняет родительский
процесс. Отдельная проверка правок обычно хранит ещё одну копию состояния.
С `--shared-header` обе задачи получают дочерние процессы от первого
парсера. Основной процесс приостанавливается после межпроцедурного анализа.
Каждая проверка правки запускается в новом процессе, читает изменённый
исходник и пишет ассемблер в отдельный файл в памяти. Родитель дожидается завершения дочерних
процессов. Любое расхождение во входных данных или нарушение протокола
прерывает опыт. Между запусками компилятор в памяти не остаётся.

Команды для отдельного образа и нового каталога приведены
[выше](#sharing-the-header-parser). Порядок двух ключей сборки важен.
Для сравнения оставь тот же образ и укажи `--prefix-probe --parallel-setup`
вместо `--shared-header` в обоих скриптах. Совмещать эти режимы нельзя.
Выбери новый путь для результата.

Ключ `--parent-memory` перед A читает в Linux `smaps_rollup` двух
приостановленных компиляторов с общим парсером или трёх с отдельным.
PSS делит общие страницы памяти между владельцами, RSS считает их у
каждого. Для частной памяти складываем чистые и изменённые страницы.
Это разовый снимок без драйвера, тестовых скриптов и пика потребления
во время компиляции.

### Как разобрать отказ

При отказе после выбора теста скрипт отбрасывает результат и пробует
собрать ту же редакцию обычным GCC. Если в каталог можно записать файл,
в `declined.json` останутся стадия, числовые счётчики и исход обычной
сборки. Такой отчёт не засчитывается как успешный замер. Его можно прочитать
по-русски следующей командой.

~~~sh
python3 -B -Werror "$d/../refusal.py" /work/late-shared/declined.json --ru
~~~

Если разошёлся ассемблер, `difference_offset` указывает первый различный
байт от начала файла, считая с нуля. По границам пробной сборки
`difference_region` принимает значение 1 до первой правки, 2 внутри
изменённой функции, 3 вне неё до контрольной точки и 4 начиная с этой
точки. В случае 2 поле `changed_body` сообщает номер функции в трассе,
а `body_offset` показывает смещение в байтах от её начала. Если проверка
прервалась раньше, может быть известен только номер первой изменившейся
функции или промежутка. Пропущенное поле означает, что установить
соответствующий факт не удалось. В файле нет исходного текста, имён
файлов, сообщений компилятора, байтов объекта или ассемблера.

Даже при отказе до запуска бэкенда скрипт может сравнить ассемблер
обычной сборки со снимком A в памяти. Точное число изменённых функций
`ordinary_bodies` появляется только при совпадении символов, границ
функций и каждого байта снаружи. Если `ordinary_covered = 0`, число
неизвестно. При наличии `ordinary_offset` и `ordinary_body_offset` можно
найти первое отличие в A от начала файла и соответствующей функции.
Эта дополнительная проверка запускается только после успешной обычной
сборки при отказе и не разрешает повторное использование кода.
