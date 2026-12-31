# Appending explicit C++ template parameters in constant time

**Long generated template lists benefit. The controlled Qt test was flat.** In a first x86-64 Linux run, a file with eight declarations of 4,096 type parameters each took 13.6% of the original frontend time. Across three Qt Creator sources, the longest list had **11** entries. This experimental patch is outside the default compiler. [По-русски](#по-русски)

## Change and scope

The [standalone patch](parmtail.patch) changes one function in GCC 16.2,
`cp_parser_template_parameter_list`. The parser keeps the head for
`end_template_parm_list` and passes the last node to `process_template_parm`
or `chainon`. Both append one node and return the list passed to them, or
the new node on the first append. The original index calculation stays in
`cp/pt.cc`. Each nested list owns its own cursor. The cursor is checked
after every append in checking builds.

For a list of width *n*, the old append loops followed
`(n−1)(n−2)/2` non-null links. The cursor avoids those traversals. This
counts the append phase only. Building the final vector still takes linear
time. GCC already passes the tail for implicit parameters. The separate
`grow_tree_vec` call there uses `ggc_realloc`, and changing the allocation
policy would need evidence of actual moves.

## Measurements

Each synthetic source contains exactly 32,768 explicit type parameters,
split over declarations of equal width. Each number is the median elapsed
time ratio of the trial to the control over paired `cc1plus` invocations.
Smaller values mean less time. Each row compares compilers on the same
source file. Different widths change both the source length and number
of declarations. No PCH, build cache, assembler or program linker was used.

| Parameters per declaration | [Mac, 6 pairs](results/mac-six.json) | [Mac, reverse, 12 pairs](results/mac-reverse.json) | Linux x86-64, first 8 pairs |
|---:|---:|---:|---:|
| 1 | 0.97726 | 0.99790 | 1.00341 |
| 8 | 0.99930 | 0.99698 | 0.99011 |
| 64 | 0.94150 | 0.93382 | 0.96112 |
| 256 | 0.81906 | 0.80503 | 0.80147 |
| 1,024 | 0.54337 | 0.52624 | 0.41223 |
| 4,096 | 0.08542 | 0.08366 | 0.13633 |

The Linux figures are bench summaries. Raw native timings remain on the
machine. The Mac is an arm64 host running the Linux x86-64 cross frontend.
Apple Clang rebuilt the parser with the original `-O2 -g0` flags against
the exp2 tree and regenerated the compiler checksum. The first Mac report
combines the three Qt inputs measured by the exprstack runner and a
separate synthetic run with the same image hashes. The former's trial
label was changed from `stack` to `tail`. Its original report hashes are
recorded under `origin`. The second synthetic run reverses the input order.

## Why the Qt result needs controls

[Instrumented compiler images](results/mac-vectors.json) recorded 22,585
nonempty explicit parameter lists in the three Qt translation units.
18,350 of them (81.25%) contained one or two parameters. Neither length
requires following a non-null link during append. The model predicts
17,186 avoided links across all three inputs.

| Input | Lists | Parameters | Avoided links | Max width |
|---|---:|---:|---:|---:|
| changestatecommand.cpp | 7,530 | 13,998 | 5,731 | 11 |
| imagecontainer.cpp | 7,592 | 14,130 | 5,752 | 11 |
| instancecontainer.cpp | 7,463 | 13,896 | 5,703 | 11 |

The first Linux Qt screen won 24 of 24 pairs at a pooled median ratio of
0.99552. Reversing the input order and running 12 pairs per file gave
36/36 wins at 0.99600 wall and 0.99617 CPU. The wall ratios were 0.99588
for state, 0.99706 for image and 0.99514 for instance. Repeating the same
two executable images still leaves their layout as a possible factor.

On the Mac the first trial won
8/18 at 1.00219. The [fixed source-location repeat](results/mac-fixed.json)
won 8/18 at 1.01690. An [A/A check](results/mac-control.json) independently
rebuilt the same sources twice with fixed `#line` paths. Both parser objects
were byte-identical, as were both executables. Yet this comparison still
produced 11/18 wins and 0.96250, demonstrating considerable host noise.
The Mac object span of the modified parser function grew by 60 bytes.
Changes in code layout could affect unrelated hot functions.

The [single-image screen](results/mac-paired.json) keeps both parser
implementations at fixed addresses in one process image. A static local
reads the selector once per process, reports the chosen mode, and dispatches
to the selected non-inlined function. The marker is required exactly once
and removed before checking the remaining diagnostics. This avoids
relinking the rest of the compiler between trials. Each block shuffles the
input sequence and chooses ABBA or BAAB independently per input using a
recorded seed. The runner reports both orderings and ratios of time sums
within balanced blocks. With four pairs per input, Mac Qt had 7/12 wins at
0.99306, while the block totals were 1.01210 and 1.03019. The short local
run does not establish a Qt speedup.

### Native single-image control

On Linux x86-64 the same-image comparison reproduced the gain on long
parameter lists and removed the earlier apparent Qt gain. With 12 pairs
per input, the trial/control wall ratios were 0.997048 for width 8,
0.811852 for width 256 and 0.134483 for width 4,096. The last two won all
12 pairs each. Qt ratios were 0.999086 for state, 1.000215 for image and
1.000846 for instance.

| Native Qt test | Wall | CPU | Wall wins | AB | BA | Median block ratio |
|---|---:|---:|---:|---:|---:|---:|
| Both paths in one image | 1.000057 | 1.000133 | 17/36 | 1.000500 | 0.999647 | 1.000242 |
| Same control path twice | 1.000018 | 0.999935 | 12/24 | 0.999493 | 1.000267 | 1.000159 |

The block ranges overlap (0.999171–1.000371 and 0.999235–1.000609).
The roughly 0.4% improvement between separate executables is consistent
with link layout or other image-specific effects. It cannot be credited
to the cursor. The switch still puts the two local functions at different
addresses, so these results do not identify a particular cache or alignment
effect. The release decision is to keep this out of the default build.

### Two separate copies of the same program

A second build of the baseline produced identical `parser.cc` but a different `parser.o`. The two linked images also differed in `.text` and `.rodata`. We declined that pair before timing. The cause of the differences remains open.

For a separate A/A control we copied the original binary to a different directory on the same host. [control.py](control.py) required distinct inodes, identical file digests and equal compiler outputs. Over six pairs per file, the second copy took 1.008432, 1.008070 and 1.007042 times as long on state, image and instance. It was slower in all 18 pairs. This demonstrates that even identical executable bytes do not eliminate systematic differences in a comparison across files. It does not identify the cause. Prefer the same-image crossover above for attributing a small change.

## Correctness and recovery

The [focused suite](diagnostics.py) exercises 10 accepted programs in
C++98 through C++26 and 11 rejected inputs. The runner checks status,
diagnostics, assembly and dependencies. A separate [comparison](results/mac-corpus.json)
covered 1,381 standalone files from `g++.dg/template`. The two compilers
agreed byte for byte on diagnostics and assembly with 875 accepted and
506 rejected inputs. This uses a fixed GNU++20 mode and skips preprocessor
directives, special options and ICE directives. It has no DejaGNU oracle.

The [vector trace](vectors.py) observes the actual vector immediately
after `end_template_parm_list` consumes and detaches the input list.
Both instrumented images produced identical traces and diagnostics for
the 21 focused cases, five additional recovery cases and the Qt inputs.
[The recovery test](inspect_vectors.py) requires the preceding nodes,
the error position and a valid following declaration. For example,
`class A, int Z, Missing N, class B` yields `A@0 Z@1 ! B@1` followed by
`U@0 N@1` in both builds. The repeated index is upstream behavior after
an error marker. An empty slot between commas can instead produce an
anonymous parameter, as in `A@0 _@1 B@2`. A missing name and an explicit
error marker therefore need separate tests.

## Reproduce on Linux x86-64

Use a disposable GCC 16.2 [native ThinLTO workspace](../../BUILD.md) and
the Qt Creator inputs from [exprstack](../exprstack/). Set `work` to the
directory containing `src-igcc` and `native`, `qmlcomm` to the Qt Creator
input tree and `private` to the extracted private Qt header root. Run from
this directory. Output paths must be new. The trial builds replace only
the parser object and the compiler checksum and use a private ThinLTO cache.

~~~sh
out=$(mktemp -d "$work/parmtail.XXXXXXXX")
bash build "$work" "$out/a" base
bash build "$work" "$out/b" tail
a=$out/a/cc1plus
b=$out/b/cc1plus
python3 -B compare.py "$a" "$b" "$out/timings" --source "$qmlcomm" --private "$private" --rounds 8
python3 -B verify.py "$out/timings/report.json" --reference results/mac-six.json
python3 -B corpus.py "$a" "$b" "$work/src-igcc" "$out"
bash build "$work" "$out/a2" base
if cmp -s "$a" "$out/a2/cc1plus"; then
  python3 -B control.py "$a" "$out/a2/cc1plus" "$out/control" --source "$qmlcomm" --private "$private"
fi
mkdir "$out/copy"
cp "$a" "$out/copy/cc1plus"
python3 -B control.py "$a" "$out/copy/cc1plus" "$out/copy-control" --source "$qmlcomm" --private "$private" --rounds 6
bash build "$work" "$out/pair" paired
python3 -B paired.py "$out/pair/cc1plus" "$out/crossover" --source "$qmlcomm" --private "$private" --rounds 12 --seed 162053
python3 -B paired.py "$out/pair/cc1plus" "$out/noise" --source "$qmlcomm" --private "$private" --rounds 8 --seed 162053 --negative --cases state image instance
GCC16_SOURCE="$work/src-igcc" python3 -B test_parmtail.py
~~~

Omit the Qt options for synthetic-only comparisons. For two additional,
untimed vector traces run these commands.

~~~sh
bash build "$work" "$out/va" vectors-base
bash build "$work" "$out/vb" vectors-tail
python3 -B inspect_vectors.py "$out/va/cc1plus" "$out/vb/cc1plus" "$out" --source "$qmlcomm" --private "$private"
~~~

The paired image and the vector tracer are measurement tools only.
The distributable patch contains neither environment lookups nor logging.

## Patch scope and compatibility

[parmtail.patch](parmtail.patch) changes one function, with one local cursor
and a temporary for the append result. It leaves the function signatures,
parser object and `cp/pt.cc` unchanged. There are no new options. The
patch applied and reversed with zero fuzz on private copies of all three
trees. Use the generated standalone diff for GNU and exp2. For Lab6 apply
the diff only to a private copy **after** the watch, editor and DWARF
adaptations. The generator intentionally accepts only the pinned upstream
input. The Lab6 lexer is unaffected.

| Tree | Function signature | Original line after the edit | SHA-256 prefix before → after clean patch |
|---|---:|---:|---|
| GNU 16.2 and exp2 | 20548 | 20590 | `ceafcd2ad836` → `5354fff723c3` |
| [Lab6 staged parser](../../../compiler/lab5/gcc/cp/parser.cc) | 20868 | 20910 | `9c1e30c104fc` → `e697eccb0cba` |

Line accounting uses LF boundaries, since form feeds would otherwise
shift the diff by two lines. For a private location-preserving build,
restore the corresponding line from the table before the next-token
comment. Both staged Lab6 parser objects compiled with Apple Clang.
The sets of 897 undefined symbols and 140 externally defined names matched.
This was a compatibility check only. No Lab6 package was relinked.

## По-русски

На списке из 4096 параметров Linux x86-64 потратил примерно в 7,3 раза
меньше времени на специально сгенерированный исходник. Измеряли полный
запуск фронтенда. Ускорение касается именно длинных объявлений. В трёх
файлах Qt Creator 81,25% списков имеют длину один или два, а самый длинный
содержит 11 параметров. Первая нативная серия дала 24 победы из 24 при
медиане 0,99552. В обратном порядке получили 36 побед из 36 с медианой
0,99600. Затем сравнили оба алгоритма в одном бинарнике. На Qt вышло 17 побед
из 36 и отношение времени 1,000057. При повторном запуске старого
алгоритма с обеих сторон получили 1,000018. Первоначальные 0,4%
ускорения на Qt нельзя приписать самой правке. На 4096 параметрах
сохранилось ускорение примерно в 7,4 раза.

Повторная сборка дала другой `parser.o` при одинаковом `parser.cc`. Для контроля взяли отдельную побайтную копию исходного бинарника в другом каталоге. Во всех 18 парах она была медленнее первой, по медианам трёх файлов на 0,70–0,84%. Причину не установили. Для измерения малых эффектов основной ориентир — смена алгоритма внутри одного файла.

Парсер сохраняет начало списка и указатель на его последний элемент.
Когда очередной параметр разобран с ошибкой, прежние элементы остаются
на месте. Это проверили и по сообщениям компилятора, и по содержимому
готового вектора. При пропуске параметра между запятыми GCC может
восстановить анонимное объявление. Неизвестный тип даёт узел ошибки,
после которого GCC снова начинает нумеровать с единицы. Оба варианта
воспроизводятся точно. Неявные параметры уже передаются через хвост.

Проверка из одного бинарника отделяет выбор алгоритма от изменений
расположения других функций при линковке. Для каждого входа генератор
с фиксированным начальным значением выбирает порядок ABBA или BAAB.
В режиме `--negative` обе стороны запускают исходный код. Результаты
диагностических сборок не включены в замеры обычных компиляторов.

Для Lab6 проверили прямое и обратное наложение патча, смещение в 320
строк и сборку двух объектов без замены пакета. Правка остаётся в опытах.
