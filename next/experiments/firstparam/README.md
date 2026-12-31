# Reject unrelated C++ overloads by the first parameter

**The prefix walk saved 26–35% on four large overload sets on x86-64 Debian.** Nine real Qt Creator files showed a much smaller median saving of 0.16%. The first attempt checked just one parameter and slowed down two large sets that shared it. Both versions target overload declaration checking and remain outside the default compiler. [По-русски](#по-русски)

## Why this can work

[GCC 16.2 duplicate_decls](https://github.com/gcc-mirror/gcc/blob/releases/gcc-16.2.0/gcc/cp/decl.cc) first calls `decls_match`. When ordinary functions differ, the later ambiguity test can call `compparms` again. Both comparisons must fail if the first parameter types are known to be different under GCC's strict canonical comparison. The trial rejects those pairs before entering the full routine. It still walks each overload set, so large sets still have quadratic cost.

The shortcut requires two function declarations with `FUNCTION_TYPE` and distinct, non-null canonical first-parameter types. Ordinary virtual methods use `METHOD_TYPE` and stay on the original path. It also keeps C linkage, undeclared built-ins, deduced returns, constrained hidden friends, structural parameter comparisons, runtime checking and disabled canonical types on the full path. The original routine remains in the image once. A test-only selector reads `IGCC_TEST_FIRSTPARAM` once per process and emits a mode marker when the variable is present. The shared runner checks the marker and removes exactly that line before comparing diagnostics.

## First-parameter screen on macOS targeting Linux x86-64

Each number is the median of the individual trial/control elapsed time ratios. A/B compares the shortcut with the ordinary routine. A/A uses that ordinary routine on both sides to expose timing variation. The synthetic rows have eight pairs per source. There is no PCH, compiler result cache, assembler or linker in these timings.

| Input | A/B | A/A |
|---|---:|---:|
| 256 ordinary overloads | 0.9827 | 0.9806 |
| 1,024 ordinary overloads | 0.8695 | 0.9685 |
| 2,048 ordinary overloads | 0.8465 | 1.0418 |
| 256 hidden friends | 0.9599 | 1.0136 |
| 1,024 hidden friends | 0.8449 | 1.0055 |
| 2,048 hidden friends | 0.7474 | 0.9593 |

### Counterexamples with a shared first parameter

Six pairs per source measured the cost when this shortcut cannot reject any candidate. Ordinary functions take `int` followed by a distinct class type. The hidden friends take a common stream reference and a distinct class reference. This pattern also appears in stream insertion APIs.

| Input | A/B | A/A |
|---|---:|---:|
| 256 ordinary overloads, second parameter varies | 1.0010 | 1.0102 |
| 1,024 ordinary overloads, second parameter varies | 1.0371 | 0.9942 |
| 2,048 ordinary overloads, second parameter varies | 1.1070 | 1.0163 |
| 256 hidden stream operators | 1.0208 | 1.0140 |
| 1,024 hidden stream operators | 1.0681 | 1.0030 |
| 2,048 hidden stream operators | 1.0889 | 1.0197 |

On three Qt Creator inputs the median A/B ratio was 0.9795 over 18 pairs. A/A was 1.0194 and A/B varied strongly with order (0.9396 versus 0.9937). The Qt timing difference is comparable to the control variation, so this screen cannot establish a Qt speedup.

## Follow-up with a shared parameter prefix

The optional `prefix` image first skips consecutive parameters for which the two argument lists contain exactly the same type node. It stops at the first different node, a shared list tail or the end of either list. It can reject the pair only if two different, valid canonical types are still available. A shared tail, a length difference or two aliases with distinct nodes but the same canonical type all return to GCC's complete check. It does not assume that different spelling or different pointers make two types different.

This addresses a common stream overload shape. The first parameter is a reference to the stream in every overload, so the useful distinction is the second parameter. The additional prefix walk can cost time on long matching lists, especially when GCC must still compare them in full. Neither variant removes the quadratic traversal of the overload set. The ordinary and prefix variants live in distinct images. Each image contains the unchanged full routine and its own selector, so compare each trial against its own control.

### Results with the prefix walk

The same Mac host ran six pairs per input on the `prefix` image. Each A/A control used this image with the shortcut disabled on both sides. The four large sets and the five small-group inputs ran in separate blocks.

| Input | A/B elapsed ratio | A/A elapsed ratio | A/B wins |
|---|---:|---:|---:|
| 2,048 ordinary overloads | 0.8087 | 0.9714 | 6/6 |
| 2,048 hidden friends | 0.7458 | 0.9616 | 6/6 |
| 2,048 ordinary overloads, second parameter varies | 0.8295 | 0.9966 | 6/6 |
| 2,048 stream operators | 0.7497 | 0.9504 | 6/6 |
| 16,384 distinct names | 0.9847 | 0.9958 | 3/6 |
| Two overloads per name | 1.0268 | 1.0084 | 1/6 |
| Four overloads per name | 0.9887 | 0.9837 | 4/6 |
| Eight overloads per name | 0.9664 | 1.0013 | 4/6 |
| Sixteen overloads per name | 0.9739 | 1.0134 | 4/6 |

The shared-prefix variant recovered both large counterexamples. With only two overloads per name it was slower in five of the six pairs. Small effects need a longer run under steadier conditions. Every declaration in the small-group workload has a distinct signature within its group.

Nine [Qt Creator inputs](../qtscreen/) ran on the same prefix-enabled image with four paired comparisons each. Assembly, diagnostics and dependency hashes matched. The median elapsed ratio over 36 pairs was 1.0076, with 15 wins. Taking the median of the two ratios of total time per block gave 0.9997. Both observations are consistent with little change on these files. The three legacy inputs had a median ratio of 1.0254. The six heavier inputs gave 1.0044. The synthetic speedups do not establish a Qt speedup.

### Native x86-64 Debian results for the prefix walk

Each large input ran six pairs with the shortcut and six control pairs with the shortcut disabled on both sides. The columns give median elapsed time ratios. Each small-group input ran four pairs. An entry below one means the trial finished sooner.

| Declarations per name and shape | Trial / control | Control / control | Trial wins |
|---|---:|---:|---:|
| 2,048 ordinary overloads | 0.742342 | 0.998486 | 6/6 |
| 2,048 hidden friends | 0.647017 | 1.001816 | 6/6 |
| 2,048 ordinary overloads, second parameter varies | 0.742199 | 0.993372 | 6/6 |
| 2,048 stream operators | 0.663927 | 0.998122 | 6/6 |
| 1 per name | 0.998406 | — | 3/4 |
| 2 per name | 0.982216 | — | 4/4 |
| 4 per name | 0.972582 | — | 4/4 |
| 8 per name | 0.959770 | — | 4/4 |
| 16 per name | 0.931633 | — | 4/4 |

All 130 native diagnostic and resolution comparisons matched. The large groups deliberately concentrate work in overload handling. The one-per-name case gives little evidence of a change. The small-group results use fewer pairs and have no separate control series.

The native Qt Creator run used `--group all --rounds 4 --seed 162053`. Across nine files the elapsed ratio was 0.998424, with 31 wins in 36 pairs. The three legacy files gave 0.998333 (11/12) and the six heavier files 0.998769 (20/24). Both orders showed a small reduction, with ratios of 0.998260 and 0.999023. The median ratio of total elapsed time per block was 0.998493, ranging from 0.998027 to 0.998959. The paired CPU ratio was 0.998506 (30/36). The `children` case was slightly slower at 1.000466 (1/4). These are single-file compiler timings. No project-wide speedup has been established.

### Checks

The diagnostic suite compares accepted and rejected code in C++23 under defaults, `-pedantic`, `-pedantic-errors`, `-fchecking=2` and `--param=use-canonical-types=0`. It covers virtual overrides, constrained friends, dependent types, parameter packs, aliases, C linkage, identical prefixes and malformed declarations. Both test images matched their respective controls in all 130 comparisons.

Both enabled paths also ran against a separately relinked unchanged front end on 2,339 freestanding inputs from GCC's `g++.dg` suite. Exit status, diagnostics, assembly and dependencies matched. All three compilers accepted 1,335 and rejected 1,003, with one shared “sorry, unimplemented” result. This differential screen does not check DejaGNU expectations.

## Reproduce on Debian x86-64

Use the existing private GCC 16.2 [native ThinLTO build](../../BUILD.md), the matching toolchain and a new directory. The reusable [paired runner](../parmtail/paired.py) alternates both directions inside each block. Use [qtscreen](../qtscreen/) with `--switch firstparam` to measure the heavier Qt inputs.

~~~sh
set -eu
d=next/experiments/firstparam
out=$(mktemp -d "$work/firstparam.XXXXXXXX")
bash "$d/build" "$work" "$out/image" paired
image=$out/image/cc1plus
compare_igcc_overloads() {
  report=$1
  rounds=$2
  shift 2
  python3 -B "$d/run.py" "$image" "$out/$report-ab" --rounds "$rounds" --cases "$@"
  python3 -B "$d/run.py" "$image" "$out/$report-aa" --rounds "$rounds" --cases "$@" --negative
  python3 -B "$d/verify_results.py" "$out/$report-ab/report.json" "$out/$report-aa/report.json"
}
compare_igcc_overloads first 8 global-256 global-1024 global-2048 friend-256 friend-1024 friend-2048
compare_igcc_overloads shared 6 last-256 last-1024 last-2048 stream-256 stream-1024 stream-2048
python3 -B "$d/check.py" "$image"
python3 -B "$d/test_firstparam.py"
~~~

Continue in the same shell to run the prefix trial. The last command uses the prepared Qt source and private headers from qtscreen. The five small-group cases each contain 16,384 function declarations with no duplicate signatures. The number in the case name gives the overloads per name. Two additional distinct anchor overloads ensure a mode marker even when all measured function names are unique.

~~~sh
bash "$d/build" "$work" "$out/prefix" prefix
image=$out/prefix/cc1plus
compare_igcc_overloads prefix-large 6 global-2048 friend-2048 last-2048 stream-2048
compare_igcc_overloads prefix-small 6 small-1 small-2 small-4 small-8 small-16
python3 -B "$d/check.py" "$image"
python3 -B "$d/../qtscreen/run.py" "$image" "$out/prefix-qt" --switch firstparam \
  --source "$qmlcomm" --private "$private" --group all --rounds 4
~~~

Each invocation checks output hashes within a run. Generated inputs move when using another working directory, so their dependency files contain a different absolute name. Cross-run checks compare generated source, assembly and diagnostic hashes. For an unchanged external Qt source path, dependency digests must also match.

## По-русски

Для двух перегрузок функции иногда достаточно посмотреть на тип первого параметра. Если GCC уже знает, что типы разные, повторная проверка списка параметров не нужна. Эксперимент оставляет сложные случаи обычной проверке GCC. Если у всех функций первый параметр одинаковый, например ссылка на поток у `operator<<`, дополнительная проверка только мешает. На двух таких примерах с 2 048 перегрузками время выросло на 9–11%. Второй опыт пропускает общий префикс параметров, пока типы представлены одним и тем же узлом GCC. Так можно проверить различие во втором параметре. Если доказать различие по-прежнему нельзя, выполняется обычное сравнение. На 2 048 вариантах потокового оператора время сократилось примерно на четверть. На группах всего из двух перегрузок проверка, напротив, часто стоила лишнего времени. На девяти файлах Qt Creator уверенного ускорения нет.

На Debian x86-64 при 2 048 перегрузках на имя время сократилось на 26–35%. Все четыре больших примера выиграли каждую из шести пар. В небольших группах из 2–16 перегрузок наблюдали сокращение времени на 1,8–6,8%, по четыре пары на размер. При единственном объявлении на имя разница составила лишь 0,16%. Все 130 проверок диагностики и выбора перегрузки совпали с контрольной версией.

На тех же девяти файлах Qt Creator под Debian x86-64 новая версия выиграла 31 из 36 пар. Медианная экономия составила 0,16% по времени и 0,15% по процессорному времени. У файла `children` время даже выросло на 0,05%. Такой результат относится к отдельным файлам и не позволяет обещать ускорение всего проекта.
