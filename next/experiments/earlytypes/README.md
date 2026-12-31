# One search for two missing C++ class bindings

**A generated class with 4,096 distinct methods compiled 1.49–1.57× faster in two local trials.** Three Qt Creator source files gave conflicting results. This experiment stays out of the default compiler. [По-русски](#по-русски)

The follow-up [same-executable comparison](../earlypaired/) and [six additional Qt files](../qtscreen/) isolate this change from differences in compiler layout. [Independent counters](../bindingcounts/) show how much work was avoided and check every predicted miss.

## What changes

In GCC 16.2, [get_class_binding](https://github.com/gcc-mirror/gcc/blob/releases/gcc-16.2.0/gcc/cp/name-lookup.cc) calls `lookup_member` for a type, then again for a value. An incomplete class can have a long linked list of declarations. On a miss, both calls may walk the whole list.

The trial checks the innermost open class while it is still being defined. It requires the main variant, a matching hierarchy node and no base classes. Under those conditions `complete_type` cannot instantiate this class, and the current specialization already matches. A single pass checks all field names and a separate check covers the method vector. Only a miss in both permits an early return. Anonymous aggregates, possible matches, conversion operators, modules and inherited cases keep the original lookup. No result survives the call. The time complexity for a class of many distinct names is still quadratic.

## Local screen

Two runs used the same pair of native macOS front ends targeting x86-64 Linux, with ten alternating pairs per input and reversed case order in the second run. The table gives median elapsed time changes for the full `cc1plus` invocation, including code generation. There was no assembler, linker, build cache or PCH.

| Input | Run 1 | Run 2 |
|---|---:|---:|
| 4,096 data members | −30.3% | −30.8% |
| 4,096 method declarations | −33.0% | −36.4% |
| 4,096 type aliases | −19.9% | −23.0% |
| Three Qt Creator inputs, pooled within each run | +3.0% | −3.7% |

Across the two Qt runs the trial won 33 of 60 pairs. That does not establish a reproducible Qt gain. The synthetic cases contain only declarations and a small function returning the size of the class. The results say little about projects spending most of their time on optimization or code generation.

## First native x86-64 Debian run

Eight pairs per input compared a matched control and trial. The ratios below are median elapsed times divided by the control time. Smaller is better. A win means the trial was faster in that pair.

| Declarations | 512 | 2,048 | 4,096 |
|---|---:|---:|---:|
| Data members | 0.97857 (5/8) | 0.85584 (8/8) | 0.70270 (8/8) |
| Method declarations | 0.95173 (7/8) | 0.72406 (8/8) | 0.62961 (8/8) |
| Type aliases | 0.96813 (7/8) | 0.72569 (8/8) | 0.58719 (8/8) |

On Qt Creator the ratios were 0.99512 (state), 0.99614 (image) and 0.99651 (instance). Across all 24 pairs the median was **0.99608**, or 0.39% less time, with 24 wins. This is a preliminary result on three files. A repeat with reversed case order matters at this scale. All 168 focused checks matched.

## Reproduce on x86-64 Debian

Use a private igcc GCC 16.2 tree with the [native ThinLTO build](../../BUILD.md), matching installed compiler, and prepared Qt inputs as for [exprstack](../exprstack/). Set `work` to the tree containing `src-igcc` and `native`. Set `qmlcomm` and `private` to the local inputs. Use a fresh output directory. Each relink copies the ThinLTO cache into its own subdirectory.

~~~sh
set -eu
d=next/experiments/earlytypes
out=$(mktemp -d "$work/earlytypes.XXXXXXXX")
bash "$d/build" "$work" "$out/base" base
bash "$d/build" "$work" "$out/leaf" leaf
a=$out/base/cc1plus
b=$out/leaf/cc1plus
python3 -B "$d/scale.py" "$a" "$b" "$out/synthetic" --rounds 8
python3 -B "$d/../exprstack/compare.py" "$a" "$b" "$out/qt" \
  --source "$qmlcomm" --private "$private" --cases state image instance --rounds 8
python3 -B "$d/check.py" "$a" "$b"
python3 -B "$d/verify.py" "$out/synthetic/report.json" "$out/qt/report.json" --rounds 8
python3 -B "$d/test_earlytypes.py"
~~~

Repeat both timing commands with fresh output paths and `--reverse`. The runners check assembly, dependencies, exit status and diagnostics before accepting a pair. The Qt runner uses its original key `stack` for the second image. The verifier checks the image identities against `leaf`, checks input and timing records, then computes the median trial/control ratios from individual measurements. It prints aggregates only. The separate language checks cover twelve cases in fourteen ISO and GNU modes from C++98 to C++26.

## По-русски

Затем запустили обе ветки в [одном исполняемом файле](../earlypaired/) и проверили [ещё шесть файлов Qt](../qtscreen/). В [отдельной сборке со счётчиками](../bindingcounts/) GCC проверил каждый из 768 800 предсказанных промахов исходным поиском. Все ответы совпали.

GCC дважды ищет имя в строящемся классе, сначала как тип, потом как значение. Если у класса нет баз и имя отсутствует и в списке объявлений, и среди методов, иногда хватает одного прохода. При малейшей неоднозначности остаётся обычный поиск GCC. Результаты между вызовами не сохраняются.

На сгенерированных классах с тысячами объявлений выигрыш повторился. На трёх файлах Qt Creator один прогон показал замедление на 3%, второй дал ускорение на 3,7%. На Debian x86-64 первый замер тех же трёх файлов дал выигрыш 0,39% и 24 победы из 24 пар. Для вывода об ускорении проекта на Qt нужны независимый повтор и более широкий набор файлов.
