# Lazy binary expression slots · Отложенное создание элементов стека

GNU GCC 16.2, private compiler experiment. No PCH or compiler result cache.
The candidate changes only gcc/cp/parser.cc. The original tree stays intact.
The source must match the digest in generate.py.

## Why this site

The x86-64 igcc exp2 cc1plus identified by
ab9964d15bd4456932677cda84ece4db71acb7e898d151610fdbc2aab0d1413c
already folds the token tests after the binary expression into one load
(0x4954799 through 0x49547c2). The more interesting work begins at
0x495444a after the checks for throw and co_yield. In the inlined binary
parser, stores zero the cp_expr fields of the 12 stack entries even if the
whole expression is a single literal. The private comparison uses two
equally linked binaries. It does not measure an installed BOLT image
against an experimental image without BOLT.

## Object lifetime

* The array contains live unions with an empty user-provided default constructor.
  A new slot has no active member. Pointers and warning markers still refer to
  array elements. Their comparison does not access an inactive member.
* The only push follows a strict precedence increase. Before that point
  cp_parser_binary_expression has assigned lhs, lhs_type and prec, then
  get_rhs assigned tree_type, loc and flags. Placement copy construction
  activates item and starts a fresh lifetime on every reuse.
* Pop is reached only when sp differs from stack. The existing decrement
  precedes reading item. No pointer into an old item survives another push.
  Trivial destruction allows reuse and early return without explicit teardown.
  Compile-time checks guard the assumptions about copying and destruction.
* The model uses generated slot, push and pop code and compares fields with an
  eager array for every depth, repeated reuse and early exit. Sanitizers on
  the model do not validate the whole compiler.

## Debian 13 x86-64

Run as the owner of the existing /work/native build. The two links reuse
objects from optimized/gcc, compiler.profdata and a private copy of the ThinLTO
cache. Keep ../specializations/trial.mk beside the experiment. Use fresh paths
and allow enough disk space for both caches. The Qt directory is qmlcomm with
commands and container sources. Omit --source to run only the parser workloads.

~~~sh
CXX=clang++-19 python3 -B test_stack.py
./build /work /work/expr0 base
./build /work /work/expr1 stack
python3 -B compare.py /work/expr0/cc1plus /work/expr1/cc1plus /work/expr-run --source /work/qmlcomm --private /work/qthdr1/root --rounds 12
python3 -B generate.py /work/src-igcc /work/expr.patch --diff
~~~

## Как читать результат

Каждая сборка заменяет только parser.o и контрольную сумму в частной линковке.
Для воспроизводимости обе копии ссылаются через #line на один исходный файл.
Сначала проходят десять проверок синтаксиса, предупреждений и восстановления после
ошибок. Дальше на каждый вход приходится одна разогревочная пара и чётное число
пар с чередованием порядка. На каждом шаге проверяются код завершения, диагностика,
ассемблер и зависимости. Сравнение идёт через cc1plus без запуска ассемблера
и компоновщика целевой программы.

В report.json сохраняются хеши и времена в наносекундах. В каждой паре первый
элемент массива означает реальное время, второй — сумму пользовательского и
системного времени дочернего процесса. Отношение stack/base меньше единицы
соответствует меньшему времени. Вход atoms нагружает разбор цепочек инициализаторов,
chains многократно создаёт отложенные операции. Они проверяют разные режимы и
сами по себе не подтверждают ускорение обычной сборки Qt.

## Mac arm64, Linux x86-64 target

The host and target are different. Apple Clang rebuilt parser.o with the
original -O2 -g0 command. The experiment regenerated cc1plus-checksum.o and
linked the existing remaining objects in their original order. The original
and trial images are identified by SHA-256 in [results/mac.json](results/mac.json).
In the linked ARM64 cp_parser_binary_expression the original prologue stores
12 zero vectors and 12 zero bytes before cp_parser_cast_expression. The
replacement removes those 24 stores. The stack still has space for 12 entries.

| Input | Median paired wall ratio | Faster pairs |
|---|---:|---:|
| atoms | 1.00700 | 2/12 |
| chains | 0.99797 | 6/12 |
| changestatecommand.cpp | 0.98126 | 9/12 |
| imagecontainer.cpp | 1.02395 | 4/12 |
| instancecontainer.cpp | 0.96435 | 10/12 |
| All three Qt files | 0.98475 | 23/36 |

Суммарная строка объединяет пары по отдельным файлам. Она не оценивает время
полной сборки. По синтетике эффекта не видно, результаты Qt разнонаправленные.
Для вывода нужен повтор на целевом компиляторе с контролем порядка и загрузки.

The focused tests matched on five accepted and five rejected inputs. The
separate [probe summary](results/probes-mac.json) covers another 91 local
examples and 447 files from the GCC testsuite. Those are differential checks
using the selection and fixed flags in ../number/probe.py. They include
expected failures and do not replace DejaGNU.

~~~sh
python3 -B verify.py results/mac.json
python3 -B verify.py /work/expr-run/report.json --reference results/mac.json
python3 -B ../number/probe.py "$CONTROL" "$TRIAL" "$TMPDIR" --source "$GNU16"
~~~

The verifier checks the full five-case format, order within pairs, diagnostic
status, generated inputs and positive times. With a reference it requires
the same input digests across platforms. Paths and toolchains can change
output digests across platforms. Byte equality is checked inside each run by
compare.py. A saved report alone cannot attest how it was collected.

## Native result on Debian x86-64

On a Ryzen 5 3600, lazy slots won **3 of 36** Qt wall-time pairs.
Median trial/control was 1.00136 for wall time and 1.00141 for CPU.
Wall ratios for state, image and instance were 1.00123, 1.00126 and 1.00170.
The atoms microbenchmark improved to 0.97180, but chains went to 1.00649.
Each case used 12 alternating pairs after warm-up. Both builds used the
same profile and ThinLTO. Output checks passed. The full run stays on the
benchmark machine. We have no evidence to enable this change for Qt.

На Ryzen 5 3600 отложенная инициализация выиграла только 3 из 36 пар
на Qt. Медианное отношение времени опыта к контролю составило 1,00136,
по процессорному времени 1,00141. На одиночных выражениях получили
0,97180, на цепочках 1,00649. Для каждого входа сделали 12 пар с
чередованием порядка после прогрева. Использовали один профиль и ThinLTO.
Сверка результатов прошла. Подробный журнал остался на стенде.
Оснований включать правку для Qt пока нет.
