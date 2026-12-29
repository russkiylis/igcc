# A smaller first lookup for cp_fold

**Up to 1.06% less compilation time across a second set of five C++ inputs.** The largest of three local tables was faster in 32 of 32 initial comparisons and 40 of 40 additional comparisons. Its median paired change was −0.93% in the first group and −1.06% in the second. The table lives only during compilation. [По-русски](#по-русски) · [Records](results/)

GCC 16.2 simplifies C++ expressions in `gcc/cp/cp-gimplify.cc`. It keeps three maps from an expression to a previous result. A hit can avoid recursion. A miss also costs time. On Qt Creator’s `main.cpp`, the instrumented version made 600,403 queries and cleared a map 16,020 times. The [experiment](slots.inc) stores a few entries close together and changes a generation number to clear a table. Anything that does not fit uses GCC's existing map.

| Input | Stock lookup (ms) | 1,024 × 1 | 1,024 × 4 | 8,192 × 4 | Queries |
|---|---:|---:|---:|---:|---:|
| sdktool addkit | 1340.6 | -0.68% | -0.85% | -1.02% | 568197 |
| Qt Creator lexer | 662.7 | -0.54% | -0.48% | -0.92% | 258439 |
| sdktool main | 1396.7 | -0.72% | -0.75% | -1.03% | 600403 |
| QtConcurrent | 2025.9 | -0.63% | -0.73% | -0.86% | 794527 |
| sdktool findkey | 1000.5 | -0.77% | -0.81% | -1.01% | 436095 |
| sdktool get | 1026.4 | -0.68% | -0.78% | -1.03% | 439751 |
| sdktool main (-g) | 1625.8 | -0.59% | -0.65% | -0.72% | 600403 |
| Qt Creator messagemanager | 1742.0 | -1.04% | -1.14% | -1.35% | 941388 |
| sdktool rmdevice | 1024.2 | -0.84% | -0.93% | -1.07% | 440194 |

Each label gives slots per map and the maximum number of consecutive slots examined. On amd64, three arrays of 8,192 entries reserve 576 KiB in total. This testing image reserves them in every mode. The normal path uses GCC's ordinary map. All four modes include the [same leaf exclusions](../seen/) and share one executable before BOLT. These percentages cannot simply be added to the change measured for the leaf exclusions or to any lab4 result.

The first four rows were selected for the initial test. One warmup and eight balanced timed rounds per input. Single-file wall time through the object and dependency file on a shared Ryzen 5 3600. No PCH, object reuse, parser session or application link. We also retained per-process CPU times.

### What could go wrong?

- A recursive call can fill the slot we just examined. The store starts a new lookup. We retain no pointer to a free slot across recursion.
- GCC can discard all three backing maps during garbage collection. A new map starts a new local generation too. The test [simulates the counter wrapping](exercise.cc) and checks all three maps against an independent implementation, including null results, spills and replacements.
- A separate pass with 1,024 slots and four probes compares answers to a full GCC map, including every local miss. The [overflow case](gxx_foldmap.py) triggered 42,535 spill stores and 58,153 lookups outside the local table. Those counters describe the checking run.
- 210 GNU inputs and 18 local examples agreed on object bytes, dependencies and exit status with exp2 in all modes. 140 compiled, 88 returned expected errors and 196 exercised hits. Of the 228, 224 had identical diagnostics. We found all message orderings for the other four in repeated control runs too.

With GCC's collection thresholds set to zero the number of backing-map creations rose from **3 to 165**. All six modes produced the same objects, dependencies and diagnostic bytes for each setting, including `-Og -g`. [The stress case](collect.py) alternates template definitions and ordinary functions. It checks one lifetime boundary and does not establish compatibility with every GCC feature.

### Reproduce

Run these offline checks without a compiler build. They require Python 3.11 or newer and a host C++17 compiler.

```sh
python3 -B next/experiments/foldmap/test_foldmap.py
python3 -B next/experiments/foldmap/verify_foldmap.py
```

To repeat on amd64 Linux, use the [profiled tree](../../BUILD.md), exp2, the pinned [source inputs](../seen/) and a fresh output directory. The default path in this test executable keeps the ordinary map. Only these scripts select a different lookup.

```sh
cd next/experiments/foldmap
JOBS=2 bash build "$WORK" "$WORK/foldmap"
python3 -B time_foldmap.py "$WORK/foldmap/cxx" "$CREATOR" "$QT_TASK" initial.json.gz
python3 -B time_foldmap.py "$WORK/foldmap/cxx" "$CREATOR" "$QT_TASK" more.json.gz \
  --cases main-debug findkeyoperation getoperation rmdeviceoperation messagemanager
python3 -B gxx_foldmap.py "$GCC" "$WORK/foldmap/cxx" gnu.json.gz
python3 -B collect.py "$WORK/foldmap/cxx" gc.json.gz
python3 -B verify_foldmap.py --source "$WORK/src-igcc"
```

## По-русски

**Время компиляции сократилось на 0,93% в первой группе и на 1,06% в дополнительной.** Вариант с 8 192 ячейками выиграл 72 из 72 пар. Это отдельный опыт в `cp_fold` на GCC 16.2. В lab4 он не входил.

GCC упрощает выражения и запоминает результат. При компиляции одного `main.cpp` из Qt Creator получилось 600 403 обращения к таким записям и 16 020 очисток таблиц. Проверили вариант с несколькими соседними ячейками и номером поколения. Чтобы забыть старые ответы, достаточно увеличить номер. Если места рядом нет, запись получает обычная таблица GCC. После рекурсивного вызова свободную ячейку ищем заново.

В таблице выше первое число означает размер одной таблицы, второе задаёт предел поиска. В самом большом варианте три массива занимают 576 КиБ на amd64. Все четыре режима проверяли в одном и том же исполняемом файле до BOLT. В каждом были включены [ранее проверенные сокращения обхода](../seen/#по-русски). Складывать эти проценты с другими замерами нельзя.

Для каждого входа провели прогрев и восемь раундов с чередованием порядка. Первые четыре строки составляют первую группу. В замер входят создание объекта и зависимостей. Линковку приложения, PCH, повторное использование объектов и сохранённый парсер здесь не применяли.

В 228 примерах проверили все режимы относительно exp2. Получили 140 успешных компиляций и 88 ожидаемых ошибок. В 196 файлах было хотя бы одно попадание. Коды завершения, объекты и зависимости совпали. Сообщения совпали побайтно в 224 примерах. В четырёх оставшихся встретились те же перестановки сообщений, что при повторных запусках exp2. Отдельно проверили переполнение, перезапись значения, очистку и переход счётчика через ноль.

[При принудительной сборке мусора](collect.py) GCC создавал таблицы **165 раз вместо трёх**. Проверили повторное создание между определениями шаблонов и обычных функций. Во всех шести режимах при одинаковых флагах совпали объекты, файлы зависимостей и диагностика, включая вариант с `-Og -g`. Это проверка конкретной границы жизни таблиц. Для внедрения всё ещё нужны замеры отдельного исполняемого файла и проверка на крупной сборке.
