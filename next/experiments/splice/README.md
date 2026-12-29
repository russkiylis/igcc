# Reusing the state right before code generation

**19.79 s → 3.75 s for two edits in one Qt Creator file**, including assembly. The median paired speedup against normal ig++ exp2 was **5.29×**. In this experiment a second GCC instance read the changed expressions, and a saved compiler process generated code through function 776 of 30,706. [По-русски](#по-русски)

**Research only. This algorithm can emit wrong code.** We reproduced an [incorrect result in a caller](../constant_use/) when a function was also used at compile time. No release or launcher uses this code. The measurements below exclude an independent comparison with a full compilation. The experiment always performs that comparison before accepting any result. It requires a fixed source tree, headers, build flags, compiler, timestamps and environment.

| GCC 16.2, amd64 | Ordinary ig++ exp2 | Experiment |
|---|---:|---:|
| First compilation | 19.81 s | 20.83 s |
| Both changes together, median of four | 19.79 s | 3.75 s |
| Loop comparison alone, once | 19.81 s | 3.71 s |
| Returned object alone, once | 19.79 s | 3.76 s |

[Full measurements](results/full.json.gz) · [Separate pilot](results/pilot.json.gz) · [Verifier](verify_splice.py) · [Earlier method](../checkpoint/)

### Why the time changed

1. The normal build already resolves the types, instantiates templates and runs interprocedural analysis. [A GCC plugin](splice.cc) pauses the `-O0 -g0` compiler just before the first `expand` pass. The parent remains in memory. A child completes the original build. We retain the original assembly (80,222,805 bytes) and dependencies. The waiting parent alone has **1,646 MiB resident**. This is a large cost for a single source file.
2. [A small input filter](tokens.py) identifies a change to a comparison or the name of a qualified returned object. The test is pinned to the Lua plugin's `settings.cpp` from Qt Creator 16.0.1. Line 403 changes the loop from `<=` to `<`. Line 512 returns `TriState::Enabled` in place of `TriState::Default`. [A diagnostic probe](observe_stages.py) connects C++ expressions in `PLUGIN_PRE_GENERICIZE` with GIMPLE in the same function. GCC represents the latter return as a record-valued assignment.
3. A fresh C++ compiler reads up to the affected functions and identifies the new expressions. It stops early. The [coordinator](semantic.py) checks the locations, declaration IDs and operator mapping. For the returned value the replacement object must already be read elsewhere in the same function, with the same type and context. The paused compiler never receives pointers from another process.
4. A new child uses the changed GIMPLE during actual GCC code generation. The test checks the assembly up to and between the two altered functions, their symbol names and surrounding directives. It copies the old suffix after function 776, assembles the complete file again and reuses the old dependency list. Changes to the suffix or dependencies are unsafe unless independently excluded. The archived object, dependencies, diagnostics and return status matched the ordinary invocation in every pair. We also compared all assembly bytes for the base, the first paired round and both individual edits.

The original file yielded just **five usable source locations in two functions**. This is a narrow demonstration. No linking, precompiled headers or exact-input object cache. Each run used one active compilation at a time. Order alternated AB, BA, BA, AB. Median stage times were 1,587 ms to read changed expressions, 266 ms for code generation, 68 ms to check and join the ranges and 1,817 ms in the assembler. The speedup is the median of the ratios, which can differ from dividing the two medians.

Run `python3 -B test_splice.py` and `python3 -B verify_splice.py` here. `time_splice.py` requires the same private Linux environment and exact Qt inputs as [the earlier test](../functions/). Do not use the plugin with a project build.

## По-русски

**19,79 → 3,75 с на двух правках в одном файле Qt Creator.** Медиана ускорения в четырёх парах составила **5,29 раза** относительно обычного ig++ exp2. Считали время до готового объектного файла. Линковка и последующая проверка полной сборкой в замер не входят.

**Этот прототип может выдать неверный код.** В [отдельном примере](../constant_use/#по-русски) изменение функции сказалось на вычислении в другой части программы. В выпусках igcc этой оптимизации нет. Проверку обычной компиляцией выполняем для каждого результата. Состояние заголовков, флаги, исходное дерево, окружение, время и компилятор зафиксированы.

В предыдущем [опыте с картой строк](../checkpoint/#по-русски) всё ещё приходилось заново разбирать шаблоны. Теперь [плагин](splice.cc) останавливает GCC после межпроцедурного анализа прямо перед первым проходом `expand`. Вся подготовленная программа остаётся в памяти. Дочерний процесс заканчивает начальную сборку. Для одного файла потребовалось **1646 МиБ резидентной памяти** родителя, около 80 МБ сохранённого ассемблера и список зависимостей. Первая компиляция заняла 20,83 с вместо 19,81 с.

В `settings.cpp` плагина Lua из Qt Creator 16.0.1 поменяли условие цикла в строке 403 и вернули `TriState::Enabled` вместо `TriState::Default` в строке 512. Свежий GCC разбирает C++ до нужных функций. [Код эксперимента](semantic.py) проверяет координаты, номера объявлений и преобразование оператора при перестановке аргументов. Новый объект того же типа и контекста должен уже читаться в другом месте этой функции. Для всего файла нашлось только **пять подходящих позиций в двух функциях**.

Дочерний процесс сохранённого GCC получает изменённые выражения в GIMPLE и генерирует код до функции 776 включительно. Всего функций 30 706. Сверяем неизменные участки до первой правки и между двумя правками, имена символов и окружающие директивы. Затем берём хвост старого ассемблера, снова запускаем ассемблер на всём файле и используем прежний список зависимостей. Любое неучтённое изменение хвоста или зависимостей может испортить результат.

На разбор правки ушло 1587 мс, на генерацию кода 266 мс, на проверку и соединение участков 68 мс, на ассемблер 1817 мс по медиане. Порядок запусков AB, BA, BA, AB. Один активный компилятор, amd64, GCC 16.2, `-O0 -g0`, без PCH и кеша готовых объектов. Ускорение вычисляем в каждой паре отдельно, затем берём медиану.

В каждой паре совпали объект, зависимости, диагностика и код возврата. На исходной сборке, первой двойной и обеих одиночных правках сравнили также весь ассемблер. Проверка записей из этого каталога — `python3 -B test_splice.py` и `python3 -B verify_splice.py`.
