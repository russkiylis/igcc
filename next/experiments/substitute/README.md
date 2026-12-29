# Substituting a known C++ type parameter

**Directly reading an already-bound type reduced elapsed compilation time by 0.30% across four inputs and 0.37% across five more.** The two sets contain 70 wins in 72 paired comparisons. A counting run compared all 2,393,154 direct answers with the full GCC 16.2 operation. Every answer was the same tree node. [По-русски](#по-русски) · [Results](results/)

For a template such as `template<class T> struct Box { T value; };`, substituting `T` with a known type often ends with a call that returns that same type unchanged. A [private build](build) replaces one object, `gcc/cp/pt.o`, before BOLT. The selector and the full path remain in the same binary on both sides. The released compiler is unchanged.

* **Qualifiers** skips rebuilding the type if the parameter contributes no additional qualifiers. It still goes through the general dispatch.
* **Flat** goes straight to the argument in a single vector. **Levels** also handles a vector of vectors, for example a method template in a class template. Both check the level and index before reading. The [early return](parameter.inc) excludes typedef variants, modules, deduction guides, level-zero placeholders, packs, missing arguments, errors and additional qualifiers.
* **Count** calls the full function after making each prediction and compares the actual pointer. It also checks whether skipping the qualifier merge would return the identical node. Counting and correctness runs are outside the timed series.

| Single source | Control (ms) | Qualifiers | Flat | Levels | Direct answers |
|---|---:|---:|---:|---:|---:|
| sdktool addkit | 1367.5 | -0.12% | -0.28% | -0.31% | 270040 |
| Qt Creator lexer | 671.5 | -0.08% | -0.27% | -0.27% | 115099 |
| sdktool main | 1426.3 | -0.11% | -0.39% | -0.38% | 281937 |
| QtConcurrent | 2060.4 | -0.11% | -0.24% | -0.16% | 320268 |
| sdktool findkey | 1021.6 | -0.14% | -0.38% | -0.36% | 232679 |
| sdktool get | 1048.3 | -0.13% | -0.37% | -0.38% | 233315 |
| sdktool main (-g) | 1656.9 | -0.12% | -0.29% | -0.29% | 281937 |
| Qt Creator messagemanager | 1785.2 | -0.14% | -0.35% | -0.41% | 421578 |
| sdktool rmdevice | 1045.2 | -0.13% | -0.32% | -0.40% | 236301 |

One compiler job, Ryzen 5 3600, Debian 13 amd64, no PCH or object reuse. One warm-up per mode and eight rotated rounds per input. Times are medians. Percentages use the median of the elapsed time ratios in each pair. Pooled medians across the 72 pairs were −0.126%, −0.315% and −0.341%. The extra 118,115 matches in nested argument vectors added little over the flat case. This result needs confirmation without the selector in a post-link optimized build.

The separate [output checks](../trials.py) matched exp2 objects, dependencies, diagnostics and exit status on all nine inputs. Of [228 regression tests](gxx_substitute.py), 140 produced objects and 88 produced expected errors. The direct path was reached in 99. Four `consteval` cases also varied in diagnostic order on exp2 itself. For each we ran the reference another 32 times. Every observed transcript appeared in the controls and the sets of lines, including repetitions, matched. This sample cannot establish general equivalence.

```sh
python3 -B next/experiments/substitute/test_subst.py
python3 -B next/experiments/substitute/verify_subst.py
```

Pass `--source GCC_TREE` to the second command to check the generated translation unit against the pinned GNU sources. The [review index](../../review/notes.tsv) identifies the related functions.

## По-русски

**Прямой выбор уже известного типа сократил время компиляции на 0,30% в первой группе файлов и на 0,37% во второй.** Выиграли 70 из 72 пар, медиана по всем парам составила 0,34%. Пока это опыт с одним исполняемым файлом без последнего этапа BOLT.

В `Box<int>` значение параметра `T` уже известно. В простом случае достаточно взять `int` из списка аргументов. Полная подстановка GCC умеет гораздо больше. Ей остаются, например, псевдонимы, пакеты параметров, неполные аргументы, дополнительные квалификаторы и диагностика ошибок.

В таблице выше отдельно проверили пропуск сборки квалифицированного типа, прямой выбор из одного списка и выбор с учётом вложенности. Для каждого входа сделали разогрев и восемь серий с разным порядком запусков. Затем в отдельном прогоне для каждого быстрого ответа вызвали полную подстановку. Все 2 393 154 результата указали на те же узлы дерева GCC. На вложенные аргументы пришлось 118 115 ответов.

На девяти входах объектные файлы, зависимости, диагностика и коды выхода совпали с exp2. Ещё 228 тестов дали 140 объектов и 88 ожидаемых ошибок. В 99 тестах сработала быстрая ветка. В четырёх случаях порядок сообщений менялся и у самого exp2. Для каждого сделали ещё 32 контрольных запуска. Новых вариантов сообщений не нашли. Выигрыш на целой сборке пока неизвестен. В установочный пакет изменение не входит.
