# Spend less time walking C++ expressions

[По-русски](#по-русски) · [Compiler profile](../pass_cost/) · [Reviewed code](../../review/notes.tsv)

**Nine kinds of C++ tree nodes require no work in two folding callbacks.** Returning early reduced median compile time by 0.61–0.82% with a switch inside one GCC 16.2 compiler. With a separate build containing just the small change, the reduction was 1.26–1.60% in nine Qt workloads. Both results are local to this test. Separate links can change code layout, so the larger figure cannot be attributed solely to the early return. No PCH, preloaded headers or object reuse.

### What changed

In `gcc/cp/cp-gimplify.cc`, `cp_fold_immediate_r` and `cp_fold_r` stop traversal on five kinds of declarations and four kinds of constants. The [complete list](terminal.inc) is deliberately small. The C++ walker and the generic walker have no further work for these nodes and `cp_fold` would return the input unchanged. A use of a declaration is distinct from a `DECL_EXPR` that introduces it. A pointer-to-member constant, complex constant, vector constant or using-declaration can have children. Their paths are intact.

On sdktool's `main.cpp` this avoids registering 159,701 leaves during immediate evaluation and 205,805 during folding. It keeps the two traversals separate. A C++20 immediate invocation in an argument must be evaluated before folding its enclosing expression.

We also tried a [compact local pointer set](visits.inc) instead of GCC's standard set. In a separate counting run it checked every insertion result against the original table. The local set alone saved 0.18–0.22%. That gain is too small to justify keeping a second implementation. The lean build retains the stock table.

### Timed compilation

The first three columns give paired changes inside one compiler image. The last two columns use two separately linked images with the same training profile, before BOLT. The time shown in seconds is the separate control median. Each treatment had eight measured pairs after warm-up. Negative values mean less elapsed time. CPU and elapsed timings are both available in [the reports](results/).

| Source | Leaves | Set | Both | Original, s | Separate leaf build |
|---|---:|---:|---:|---:|---:|
| main | −0.82% | −0.22% | −0.82% | 1.411 | −1.52% |
| findkeyoperation | | | | 1.012 | −1.58% |
| getoperation | | | | 1.038 | −1.57% |
| rmdeviceoperation | | | | 1.034 | −1.50% |
| addkitoperation | −0.79% | −0.20% | −0.88% | 1.354 | −1.49% |
| main with debug info | | | | 1.640 | −1.26% |
| QtConcurrent tasks | −0.61% | −0.18% | −0.70% | 2.041 | −1.26% |
| Lexer | −0.63% | −0.19% | −0.71% | 0.666 | −1.30% |
| Lua messagemanager | | | | 1.758 | −1.60% |

The leaf-only mode won 31 of 32 pairs in the single image. Both changes won 32 of 32. The separate leaf build won 72 of 72. Tests use a single compile process at a time with real object and dependency files, a warm filesystem and no linking of the application. Empty cells indicate workloads outside the four-way trial.

### What matched

Both trials compiled 210 GNU C++ test files and [eight local cases](gxx_seen.py). The [harness](../gxx_cases.py) uses fixed flags and checks compilation only. It does not run DejaGnu or claim to reproduce every upstream test directive.

All 134 objects, 218 dependency files and 218 statuses agreed with the control in each trial. Of 84 rejected inputs, 80 had identical diagnostic bytes across modes. In four `cpp2a/consteval-prop` cases (3, 8, 9, 11), the order of messages varied. Repeating the unmodified exp2 compiler 32 times for each input produced two, four, two and two variants respectively. We keep their individual hashes. Every experimental transcript matched a complete control transcript byte for byte. Matching sorted lines alone is insufficient. The 214 strict matches and four variable cases remain separate.

### Recheck

```sh
python3 -B next/experiments/seen/test_seen.py
python3 -B next/experiments/seen/verify_seen.py
```

Optional `--source` and `--gcc` arguments take the extracted GNU source root and the pristine 16.2.0 archive. They check both regenerated units and all test sources. The standalone set exercise also ran with AddressSanitizer and UndefinedBehaviorSanitizer. It compares 3,366,048 decisions with a reference on that input. It exercises allocation, collisions, growth, clearing and independent lifetimes.

To repeat on a matching Linux [research build](../../BUILD.md) with the [Qt workload](../pass_cost/), use new directories and output files. `$GCC` is the original source archive. Scripts never install anything.

```sh
cd next/experiments/seen
JOBS=2 bash build "$WORK" "$WORK/visit" trial
python3 -B time_seen.py "$WORK/visit/cxx" "$CREATOR" "$QT_TASK" basic.json.gz
python3 -B gxx_seen.py "$GCC" "$WORK/visit/cxx" gnu.json.gz
JOBS=2 bash build "$WORK" "$WORK/leaf" leaves
old="$WORK/native/optimized/gcc/cc1plus"
new="$WORK/leaf/cc1plus"
python3 -B separate.py "$old" "$new" "$CREATOR" "$QT_TASK" separate.json.gz
python3 -B check_leaves.py "$old" "$new" "$GCC" standalone.json.gz
```

## По-русски

**У девяти видов узлов дерева C++ можно сразу завершить обход в двух местах GCC.** Например, встретив использование параметра или целую константу, компилятор заносил адрес в таблицу посещённых узлов. Для этих узлов оба обработчика обхода уже закончили работу. На одном `main.cpp` убрали 365 506 таких обращений. Объявление новой переменной, получение адреса функции и составные константы по-прежнему требуют отдельной обработки.

Внутри одного бинарника сокращение времени составило 0,61–0,82% в четырёх задачах. В двух сборках до BOLT одна и та же правка показала 1,26–1,60% на девяти вариантах кода. Разное расположение кода после линковки тоже влияет на результат. В таблице выше приведены медианы восьми пар для каждого файла. Считали полную компиляцию до объекта и файла зависимостей. Эти числа нельзя переносить на время сборки целого проекта.

Отдельную компактную таблицу оставили в опытах. Она дала 0,18–0,22% сама по себе и мало добавила к пропуску листьев. В следующую проверку идёт короткая правка со штатной таблицей GCC.

В обеих сериях проверили 210 примеров GNU и восемь дополнительных. Совпали 134 объекта, все зависимости и статусы. По 214 примерам совпали и все байты диагностики. В четырёх примерах с `consteval` подтвердили разный порядок сообщений у самого контрольного компилятора. Каждый опытный вариант выдал один из полных исходных текстов. Эти четыре результата учитываем отдельно. Скрипты выбирают фиксированные флаги и проверяют только компиляцию. Полный комплект тестов GCC остаётся отдельной задачей.
