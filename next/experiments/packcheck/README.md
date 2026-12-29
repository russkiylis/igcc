# A GCC crash in nested C++ requirements

**A change in `gcc/cp/constraint.cc` brought the crash count down from 78 to zero across 90 targeted x86-64 compiler invocations.** All 72 valid commands compiled and all 18 deliberately invalid commands reported the expected category of error. This is an experimental [source patch](constraint.patch) for GCC 16.2.0, separate from the exp2 and lab5 packages. [По-русски](#по-русски)

## Reproduce it

```cpp
template<class... Ts>
concept C = (requires(Ts x) { requires sizeof(x) > 1; } && ...);
static_assert(C<int>);
```

Save this as `nested.cpp` and run `g++ -std=c++20 -fsyntax-only nested.cpp`. The same failure also appears in the [original example with a function call](nested.C). It occurred in both the original compiler and the patched builds before this experiment. For this example, naming the one-type check separately worked on all tested compilers.

```cpp
template<class T> concept Wide = requires(T x) { requires sizeof(x) > 1; };
template<class... Ts> concept C = (Wide<Ts> && ...);
static_assert(C<int> && !C<int, char>);
```

We kept the original crash here and used the named spelling in the general tree-walk tests. Crashes in those tests remain fatal.

## Why the second element matters

The C++ frontend can reuse a node called `ARGUMENT_PACK_SELECT` by advancing its index. A key in the constraint satisfaction cache must keep the meaning it had at insertion. GCC deliberately rejects the mutable selector in `iterative_hash_template_arg`. Hashing its address could make the result from the first element survive a change of index.

The trial snapshots a pair of pack and position for nested requirements. The second cache also records the selection, since a substituted mapping can describe the same whole pack for different local values of `x`. Substitution still sees the original arguments. We explicitly test cases where both `sizeof(x)` and `sizeof...(Ts)` matter. The assertion in `pt.cc` remains intact.

## Results

[15 inputs](cases.py) × ISO and GNU spellings for C++20, C++23 and C++26. Each row covers the same 90 commands. The matrix intentionally overrepresents the failure and includes two controls. It cannot estimate how often the issue occurs in applications.

| Compiler and platform | Expected outcomes | Internal errors |
|---|---:|---:|
| [GNU GCC 16.2, Debian x86-64](results/linux.json.gz) | 12 | 78 |
| GCC 14.2, Debian x86-64 | 12 | 78 |
| igcc exp2, before and after BOLT, each | 12 | 78 |
| lab5 in an ordinary invocation | 12 | 78 |
| [Homebrew GCC 16.2, Apple Silicon](results/arm.json.gz) | 12 | 78 |
| Debian Clang 19 and Apple Clang 21, each | 90 | 0 |
| [Trial GCC 16.2 on x86-64](results/trial.json.gz) | 90 | 0 |

* [An independent integer oracle](orders.cc) checks 341 sequences of lengths 0 through 4 with four possible sizes. For every sequence it checks three concepts and overload selection. Clang 19 and the trial both compiled, linked and executed all 12 combinations of dialect and optimization level per compiler. [Recorded checks](results/orders.json.gz)
* In a [separate sample of 1,425 GNU files](../language/results/selection.json.gz), the [trial](results/syntax-trial.json.gz) and [exp2](results/syntax-exp2.json.gz) had identical exit codes, stdout and stderr in syntax-only mode. Both accepted 788, issued ordinary diagnostics on 635, reached template depth on one and reported one unimplemented conversion. Several inputs are intentionally ill-formed. This comparison uses fixed flags and does not interpret DejaGnu annotations.
* [Unmodified GCC 16.2 on ARM macOS](../language/results/arm64.syntax.gz) returned the same statuses on those 1,425 inputs. Three diagnostic hashes differed between systems. The patched compiler itself has only been tested on x86-64.

## Verify or repeat

Run these from the repository root. With an unpacked original GNU GCC tree, the optional second command also checks that applying the patch produces the exact C++ source used in this experiment.

```sh
python3 -B next/experiments/packcheck/test_pack.py
python3 -B next/experiments/packcheck/additional.py --source /path/to/gcc-16.2.0
```

Omit `--source` for an offline check of the recorded data. For a private build on a [prepared amd64 work tree](../../../compiler/) use a new output directory.

```sh
bash next/experiments/packcheck/build /path/to/igcc-work /path/to/trial
/path/to/trial/cxx -std=c++20 -fsyntax-only next/experiments/packcheck/nested.C
python3 -B next/experiments/packcheck/probe.py trial trial.json.gz --trial /path/to/trial
python3 -B next/experiments/packcheck/orders.py /path/to/trial/cxx orders.json.gz
```

The last command also needs Clang 19. Open questions include cache memory, recursive constraints, modules, the full GCC testsuite, ordinary project cost and independent testing of the patch on ARM. No package includes this change.

## По-русски

**В экспериментальной сборке исправили падение на 78 из 90 команд.** На тех же входах она приняла все 72 корректных примера и выдала ожидаемую ошибку на всех 18 некорректных. Это [отдельная правка C++](constraint.patch). В exp2 и lab5 её ещё нет.

[Исходный пример](nested.C) содержит проверку каждого типа в пакете. GCC перемещает индекс внутри одного объекта. Если положить сам этот объект в таблицу результатов, ключ может изменить смысл при переходе к следующему типу. У GCC есть защита от такого случая, и на этих входах она останавливает компилятор. Мы сохраняем пакет и позицию отдельно для обоих уровней кеша. В самой подстановке по-прежнему доступен весь пакет типов.

[Первый короткий пример выше](#reproduce-it) воспроизводит ошибку. Во втором примере проверка одного типа вынесена в отдельный `concept`. Это рабочий обход для этого случая. Мы сохранили исходную запись и проверяем обе формы.

Проверили GCC 14.2 и 16.2 на x86 и GCC 16.2 на Apple Silicon. Падение воспроизвелось везде. Clang 19 и 21 справились. Исправленную сборку проверили на x86. В [дополнительном тесте](orders.cc) для 341 комбинации длины и порядка типов эталон вычисляется независимо через целые числа. На двух компиляторах прошли все 24 сборки с линковкой и запуском.

На отдельной выборке из 1 425 исходников GNU у exp2 и исправленной версии полностью совпали коды возврата и вывод проверки синтаксиса. В выборку входят заведомо ошибочные программы. Результат не доказывает полную совместимость и ничего не говорит о скорости сборки. Осталось измерить расход памяти, проверить рекурсивные ограничения, модули, полную серию тестов GCC и работу исправления на ARM.

[Команды для независимой проверки](#verify-or-repeat) · [Матрица исходов](results/outcomes.json) · [Рецепт сборки](build)
