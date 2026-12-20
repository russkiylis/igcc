# First namespace search in C++

This is a compiler experiment outside the Debian package. It changes [GCC 16.2 name-lookup.cc](https://github.com/gcc-mirror/gcc/blob/releases/gcc-16.2.0/gcc/cp/name-lookup.cc) in a fresh build folder. The original GCC source and the installed front ends remain in place.

**Hypothesis.** A first lookup in a namespace without inline children or relevant using directives may need just one hash table probe. The normal path also touches the namespace's visited bits and the list used to restore them. The fast path still uses GCC's `search_namespace_only`, overload handling and visibility rules.

- Qualified searches skip bookkeeping only when the search has no prior state and cannot need another namespace.
- Unqualified searches check the local using queue first. A hit or a terminal miss can return directly. On a miss requiring a parent, mark the child as seen before resuming the original traversal. An ancestor can point back to that child.
- Modules, nested lookups, tentative lookups, anonymous names and accumulated candidates use the original walk. No lookup result is cached between requests.

## Reproduce

Use the [native ThinLTO tree](../../BUILD.md) with its matching installed toolchain. The [shared build file](../specializations/trial.mk) relinks a control, a trial and a separate counter build. It changes exactly one member of GCC's list of C++ objects per variant. BOLT is off on all three. The [Qt inputs](../../../bench/github/README.md#короткий-замер-между-версиями) are local.

~~~sh
set -eu
trial=next/experiments/specializations
dir="$PWD/build/lookup-1"
bash "$trial/build" "$PWD/build/gcc16" "$dir" lookup
python3 -B bench/github/quick.py run qt.tar.xz "$dir/time.json" \
  --base "$dir/control/cxx" --candidate "$dir/early/cxx" --rounds 4
python3 -B "$trial/counts.py" "$dir/counts.json" "$dir/time.json" \
  --experiment lookup --archive qt.tar.xz --compiler "$dir/count/cxx"
~~~

## Что считать результатом

Время сравниваем по полной компиляции каждого файла. Число вызовов снимаем отдельно. `direct_q` и `direct_u` показывают, сколько квалифицированных и неквалифицированных запросов удалось начать прямым поиском. Из второй группы `resume_u` всё равно продолжают поиск в родительской области. Условие быстрого пути имеет свою цену. Большая доля подходящих запросов ещё не гарантирует ускорение.

Для проверки совместимости нужны как минимум скрытые друзья, неоднозначные перегрузки, вложенные пространства, using по нескольким путям, модули, повторный вход через ADL и ошибочные программы. Включать этот эксперимент в пакет по одному замеру нельзя.
