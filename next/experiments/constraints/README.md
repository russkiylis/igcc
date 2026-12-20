# One argument in a C++20 constraint

**Experimental replacement for one part of `get_mapped_args`.** The installed compiler does not include this experiment. See [the GCC review](../../review/notes.tsv) at `gcc/cp/constraint.cc`, line 2393.

When a normalized atomic constraint misses both GCC caches, the compiler rebuilds a template argument vector from a parameter mapping. The original path constructs one temporary list per level, copies arguments into GCC tree vectors and releases the lists. For a single level it also allocates, fills and frees an outer vector.

When there is exactly one level and one mapping entry, the candidate goes directly to the final vector. It uses the argument index rather than assuming slot zero. `make_tree_vec` uses cleared storage, so unused positions stay empty. The count of non-default arguments normally belongs to the discarded outer vector. It is left off the returned level as in the original code. Longer mappings and nested levels retain the original code.

The benchmark reports how many calls actually take this branch. A measured win must also survive checks on larger C++ projects.

## Reproduce

Start from the [native compiler build](../../BUILD.md) before deleting its ThinLTO objects. Keep the package installed. Use a fresh destination. The first two variants are timed without counters. The third collects event counts separately.

~~~sh
set -eu
dir="$PWD/build/constraints-01"
bash next/experiments/specializations/build "$PWD/build/gcc16" "$dir" constraints
python3 -B next/experiments/constraints/screen.py "$dir/report.json" --build "$dir"
~~~

[The generator](generate.py) checks the source hash before changing a copy. [The benchmark](screen.py) runs six pairs at `-std=c++20 -O0 -g0`. The library case uses standard ranges and views. The stress case forces 900 distinct template arguments, including a concept with an unused first parameter. A separate test checks diagnostics for invalid constraints. C++20, C++23 and C++26 are tested on the last two inputs. These examples cannot establish general compiler correctness.

## По-русски

После двух промахов кеша GCC создаёт из параметров ограничения новый список аргументов. Для одной пары на одном уровне прототип записывает аргумент по его индексу прямо в итоговый вектор. Позиции перед ним остаются пустыми. Это важно для концепта, который использует только второй параметр. При нескольких уровнях или нескольких парах остаётся исходный алгоритм.

Короткий тест показывает, как часто срабатывает ветка. Вывод об ускорении потребует проверки на крупных проектах.

Время измеряем на двух вариантах без счётчиков. Отдельная сборка считает обращения к функции, непустые отображения, случаи с одним уровнем, с одной парой на этом уровне и с ненулевым индексом. Последовательные группы вложены друг в друга. Команды для повторения приведены выше. В установочный пакет этот эксперимент не входит.
