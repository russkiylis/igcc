# Small visited sets in the GCC C++ frontend

**94.87% of 3,442,751 visited sets fit in local storage** on nine Qt
Creator files in a Mac experiment. The compiler still used ordinary GCC
storage for longer walks. Run-to-run variation was large enough that a
speedup on those files remains unproven. This experiment is separate from
the installed compiler. [По-русски](#по-русски)

## What runs

A compiler can reach the same syntax node through more than one edge.
Some walks must process each node once. In GCC 16.2 even many very short
walks allocate a visited set. [marks.inc](marks.inc) puts sixteen pointer
slots next to their owner and records which contain a real pointer.
It probes at most four successive slots, including wraparound. A pointer
match means a duplicate. An empty slot gets the new pointer. When all
four slots hold other nodes, every occupied slot moves to an ordinary GCC
`hash_set<tree>` before the current key is inserted. No pointer leaves
its walk. Nested traversals have separate owners.

[generate.py](generate.py) specializes GCC's pinned pre-order, tail and
type-field traversal together with the C++ language hook. It uses this
copy only for two kinds of private sets.

* In `gcc/tree.cc`, only `walk_tree_without_duplicates_1` with exactly
  `cp_walk_subtrees` enters the private C++ copy in `gcc/cp/tree.cc`.
  Ordinary calls with a caller-owned set, other language hooks and the
  original null-hook path retain their normal entry points.
* In `gcc/cp/pt.cc` the recursive pack collector and all its owners use
  the same representation. This includes the check for an unexpanded
  parameter pack, pack expansion, fixed-size packs and ordinary pack
  detection. A base initializer and its arguments still share a single
  visited set.

A copy of `libbackend.a` contains the private `tree.o`, which now refers
to the C++ frontend. **Use that archive only for this experiment's
`cc1plus`.** The native recipe verifies the archive member order and
contents before linking. The matching C++ frontend object is named
`cp-tree.o` to distinguish it from the backend's `tree.o`.
All modes include the same [foldreuse](../foldreuse/) implementation,
with extra cross-checks in the audit image.

## Native Linux x86-64

On nine Qt Creator translation units, switching the implementation inside
one optimized executable yielded a median trial/control ratio of **0.993138**
for elapsed time and **0.993253** for CPU time in [36 pairs](linux-ab.json) (seed 162240).
The trial won 36 elapsed and 35 CPU comparisons. Median elapsed ratios by
order were 0.993064 for AB and 0.993160 for BA. The block ratios were
0.994768 elapsed and 0.994671 CPU. This compares two paths in one program.
The independently linked images need their own evaluation.

## Mac measurements

The arm64 host ran Clang-optimized GCC frontends targeting Linux x86-64.
Each [Qt translation unit](../qtscreen/) ran in a fresh compiler process
without PCH or a build cache. The counting build always cross-checked
against a second, ordinary set. The local slot array occupied 128 bytes
and the reserved in-place storage for the eventual GCC set occupied 48
bytes, plus bookkeeping and alignment.

| Owner | Sets | Visits | Repeats | Grew into GCC storage | Stayed local |
|---|---:|---:|---:|---:|---:|
| C++ walks with internal sets | 2,288,422 | 6,219,188 | 420,803 | 51,790 | 97.74% |
| Pack collector | 1,154,329 | 6,702,430 | 301,925 | 124,655 | 89.20% |

Times below are trial divided by control. A value below one favors the
trial. The host clock jumped during the measurements and the trials
shared the host with other work. Treat these as a reason to measure
again under controlled conditions.

| Comparison | Seed | Wall median | CPU median | Wall pairs won | CPU block ratio |
|---|---:|---:|---:|---:|---:|
| Switched A/B | 162240 | 0.996752 | 0.988777 | 18/36 | 0.996688 |
| Switched A/A | 162241 | 1.001783 | 0.997249 | 18/36 | 1.014007 |
| Separate executables | 162242 | 1.065887 | 1.030040 | 11/36 | 1.061377 |

## Correctness checks

The [targeted cases](cases.cc) compared exact exit status, assembly,
dependencies and diagnostics in separate control and trial binaries, both
branches of the switched executable, and the audit and counting builds.
All 154 matched, including 106 accepted and 48 rejected cases. The test
checks that both owner types really exercise promotion. The host tests
also force all sixteen starting slots, duplicate keys before and after
promotion, wraparound, nested owners, random sequences and a deliberately
wrong answer in the reference set. They ran with Clang, GNU C++ and a
Clang AddressSanitizer and UndefinedBehaviorSanitizer build.

The larger compile-only comparison matched 2,048 additional GNU inputs
exactly. It covered 1,508 successful compilations, 540 rejections and
256 additional audit runs. The separate nine Qt and twenty stress cases
matched. Of another 228 probes, 224 matched byte for byte and four had
diagnostic variants observed on the control. The first run stopped on
`cpp2a/consteval-prop8.C` because 32 control retries did not reproduce one
variant. An additional 192 control runs, 64 trial runs and 64 audit runs
each covered the same four complete diagnostic transcripts and identical
other products. The original audit then passed with its unchanged
threshold. These checks do not establish full language conformance.

## Reproduce on the Linux x86-64 research workspace

Start with the [optimized GCC 16.2 workspace](../foldreuse/) and pinned
Qt source tree. Use a regular account. `WORK` contains `src-igcc` and
`native/optimized/gcc`. `OUT` is a fresh directory outside both trees,
`QML` is the Qt source and `GCC_SOURCE` contains the GCC 16.2 testsuite.
The generator also uses [seen](../seen/) and [foldreuse](../foldreuse/).

```bash
D=next/experiments/shortwalk
Q=next/experiments/qtscreen
F=next/experiments/foldreuse
bash -n "$D/build"
python3 -B -Werror -m unittest discover -s "$D" -p 'test_*.py'
JOBS=2 bash "$D/build" "$WORK" "$OUT/paired" paired
python3 -B "$Q/run.py" "$OUT/paired/cc1plus" "$OUT/ab" --source "$QML" \
  --switch shortwalk --group all --rounds 4 --seed 162240
python3 -B "$Q/run.py" "$OUT/paired/cc1plus" "$OUT/aa" --source "$QML" \
  --switch shortwalk --negative --group all --rounds 4 --seed 162241
for mode in base lean; do
  JOBS=2 bash "$D/build" "$WORK" "$OUT/$mode" "$mode"
done
python3 -B "$Q/run.py" "$OUT/base/cc1plus" "$OUT/direct" --source "$QML" \
  --trial "$OUT/lean/cc1plus" --group all --rounds 4 --seed 162242
for mode in audit counts; do
  JOBS=2 bash "$D/build" "$WORK" "$OUT/$mode" "$mode"
done
python3 -B "$D/check_shortwalk.py" "$OUT"/{base,lean,paired,audit,counts}/cc1plus \
  > "$OUT/check-shortwalk.json"
python3 -B "$F/freeze.py" "$GCC_SOURCE" "$OUT/cases.json.gz"
python3 -B "$F/audit.py" "$OUT"/{base,lean,audit}/cc1plus "$OUT/check.json" \
  --cases "$OUT/cases.json.gz" --source "$QML" --stress
python3 -B "$F/recheck.py" "$OUT/check.json" --cases "$OUT/cases.json.gz" \
  --images "$OUT"/{base,lean,audit}/cc1plus --timing "$OUT/direct/report.json"
```

Use `--quick` with [check_shortwalk.py](check_shortwalk.py) for five
focused checks. For the broader input set, follow the
[foldreuse instructions](../foldreuse/#additional-compiler-comparisons)
with these control, lean and audit executables. Set
`SHORTWALK_TEST_FLAGS="-fsanitize=address,undefined -fno-sanitize-recover=all"`
to exercise the local set under sanitizers.

## По-русски

Когда компилятор обходит дерево программы, в некоторые узлы можно попасть
несколькими путями. Повторный заход иногда нужно пропустить. GCC заводит
для этого таблицу посещённых узлов. Мы проверили, сколько таких таблиц
можно разместить прямо в стеке. На девяти файлах Qt это удалось для
**94,87% из 3,44 млн обходов**, включая поиск пакетов параметров шаблонов.

В таблице шестнадцать указателей. Если четыре соседних места заняты
другими узлами, компилятор переносит все уже записанные адреса в обычную
таблицу GCC и продолжает обход. В проверочных сборках каждое решение
сравнивается с независимой таблицей GCC. Вложенные обходы получают
собственную память.

На Linux x86-64 при переключении внутри одного бинарника новая ветка
оказалась быстрее по времени во [всех 36 парах](linux-ab.json). Медиана выигрыша составила
0,69% по времени и 0,67% по CPU. Для отдельно собранных бинарников нужен
свой замер.

На Mac переключение внутри одного бинарника дало медиану 0,9888 по CPU.
При сравнении отдельных сборок получилось 1,0300. Во время замеров часы
хоста перескакивали, параллельно шли другие задачи. По этой серии
устойчивого ускорения заявлять нельзя.

Совпали 154 целевые проверки, 2 048 дополнительных примеров GNU,
20 стресс-тестов и 9 файлов Qt. Из другой группы в 228 примеров для
четырёх менялся порядок сообщений. Первую проверку пришлось остановить.
Для проблемного случая отдельно сравнили 320 запусков. Все четыре
полных варианта сообщений встретились в каждой группе, а остальные
результаты совпали. Повтор исходной проверки прошёл с прежним порогом.

Команды выше собирают отдельные исследовательские версии `cc1plus`.
Копия `libbackend.a` с изменённым `tree.o` ссылается на внутренние
функции C++. Подключать её к другим компиляторам нельзя.
