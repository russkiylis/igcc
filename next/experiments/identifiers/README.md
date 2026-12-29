# Repeated identifier lookups in GCC 16.2

**91.53% exact hits gave no useful compile-time improvement.** A direct-mapped table for short identifiers in `libcpp/symtab.cc` could skip 93.19% of the extra probes recorded for eligible lookups. The two largest sizes split the 32 pairs almost evenly. This is an experiment only. [По-русски](#по-русски)

| Entries | Median elapsed time change | Faster pairs |
|---:|---:|---:|
| 256 | +0.094% | 11/32 |
| 2,048 | +0.004% | 16/32 |
| 8,192 | +0.003% | 15/32 |

The same compiler image runs with the shortcut off and with each table size. We used sdktool main and addkitoperation, QtConcurrent tasks and the Qt Creator lexer, one compilation at a time, eight rotations per input, no PCH or object reuse. The [measurements](results/) include the output checks. This initial screen gave no reason to run a larger suite.

The [extra table](recent.inc) compares the hash, length and all bytes of existing names up to 12 bytes long. The original table owns the nodes and handles every insertion. Expansion resets the entries. Purging, destruction and table replacement retire them. A separate counting pass with 2,048 entries runs both paths and checks the node address and collision count for each hit. It recorded 2,542,647 matches in 2,777,811 eligible lookups and 961,805 avoidable extra probes out of 1,032,113. Checking the extra table still costs work even on a hit.

### Two independent review findings

[table_cases.py](table_cases.py) extracts the exact GNU functions by source hash, uses an eight-slot test table with a mock allocator and checks two small alternatives. These changes were excluded from the compiler timings.

* In `ht_lookup_with_hash` an additional probe records a deleted slot only if another deleted slot was already recorded. Switching the test to record the **first** hole changes the insertion slot from 4 to 2 and from 2 to 1 on two constructed probe chains. The existing key behind the holes stays reachable in both versions. No compiler output error is demonstrated.
* `approx_sqrt(0.25)` returns 0.625 because the signed step already passes the stop condition. Testing both signs gives 0.500. This affects reported identifier length statistics.

Run `python3 -B test_ids.py` and `python3 -B verify_ids.py`. With `--source /path/to/gcc-16.2.0` the verifier also regenerates the modified unit and compiles and runs both independent examples. The experiment uses [the shared runner](../trials.py).

## По-русски

**91,53% попаданий в быструю таблицу не дали заметного ускорения компиляции.** Проверили четыре файла Qt в одном исполняемом файле GCC 16.2. После прогрева сделали восемь кругов на каждом входе. Чередовали выключенную таблицу и три размера. Запускали по одному компилятору без PCH и кеша объектов. В таблице выше положительное число означает рост времени. После первой серии остановились, в пакет правку не включали.

При поиске имени длиной до 12 байтов [прототип](recent.inc) сверяет хеш, длину и каждый байт. Сохраняет только уже существующие имена. Вставкой и временем жизни узлов управляет штатная таблица. При её расширении очищаем записи, при удалении узлов и замене таблицы отключаем их использование. Для 2048 ячеек отдельно проверили адреса узлов и число шагов поиска. Совпали 2 542 647 ответов из 2 777 811 подходящих обращений. Можно было избежать 961 805 из 1 032 113 дополнительных шагов при коллизиях, но и у самой проверки есть цена.

При [разборе функций](../../review/notes.tsv) заметили ещё две вещи. Обе проверены [отдельно](table_cases.py) на функциях из исходников GNU с тестовой таблицей и упрощённым выделением памяти. В замеры времени эти правки не входят.

* В `ht_lookup_with_hash` при последующих шагах поиска удалённая ячейка запоминается, только если до неё уже нашлась другая. При выборе первой удалённой ячейки вставка переходит с позиции 4 на 2 и с 2 на 1. Ключ за пропусками по-прежнему находится. Ошибку в скомпилированной программе этот пример не показывает.
* Для числа 0,25 функция `approx_sqrt` возвращает 0,625. Из-за знака первого шага цикл сразу завершается. При проверке отклонения в обе стороны получается 0,500. Это влияет на отчёт о разбросе длин имён.

Из этого каталога запусти `python3 -B test_ids.py` и `python3 -B verify_ids.py`. С ключом `--source /путь/к/gcc-16.2.0` дополнительно проверяются изменённый исходник и оба отдельных примера.
