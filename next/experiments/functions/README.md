# How much code changes in a real rebuild?

Two single-expression edits to Qt Creator's `settings.cpp` changed **one assembly function out of 30,706**. Two other edits exposed a serious limitation of reuse based on GCC dumps. In up to 1,517 functions the text of the optimized GIMPLE dump stayed the same while the assembly changed.

This is a measurement of redundant work, not a speedup. Nothing here changes normal igcc builds. [Русский](#сколько-кода-меняется-при-пересборке)

## Experiment

We extracted Qt Creator 16.0.1 from the [same pinned archive and build plan](../siblings/), compiled with the public amd64 igcc 0.5.0~exp2 engine based on GCC 16.2 at `-O0` and made each edit independently. Every row has the same 30,706 symbol names in the same order. A function includes everything between its ELF assembly `.type` and `.size`, inclusive. Unchanged means exactly the same bytes. GCC's GIMPLE text includes its function header, internal numbers and any emitted attributes. We did not strip names, renumber local labels or try to infer semantic equivalence.

| Edit in the Lua plugin | Changed GIMPLE | Changed assembly | Same GIMPLE, changed assembly | Bytes outside functions unchanged |
|---|---:|---:|---:|---|
| Line 403, change `<=` to `<` | 1 | 1 | 0 | Yes |
| Line 512, return a different enum | 1 | 1 | 0 | Yes |
| Line 512, select the enum with a condition | 16,176 | 5,824 | 1,517 | Yes |
| Line 520, replace a string literal | 2,568 | 2,081 | 831 | No |

The original assembly was 80,222,805 bytes. Of these, 27,813,555 were outside function blocks. The corresponding object was 28,144,200 bytes. An edit can affect constants, metadata, symbol names and the compiler's global counters. Changed text alone does not imply changed behavior. Matching GIMPLE text alone cannot establish identical assembly.

For each of the five inputs we compared a normal compile with a separate run using `-fdump-tree-optimized`, `-S` and the assembler. The object, dependencies and diagnostics matched in every pair. Each edit produced a different object from the original. [The report](results/changes.json.gz) contains aggregates and hashes. Use [compare.py](compare.py) for the exact changes, byte-level comparison and rerun. The offline verifier checks recorded totals, input and output identities and can reconstruct the four edits from the source archive. It does not regenerate the dumps.

# Сколько кода меняется при пересборке?

Взяли тяжёлый файл `settings.cpp` плагина Lua из Qt Creator 16.0.1. Дважды одна маленькая правка меняла ассемблер ровно одной функции из **30 706**. Изменение ветвления и строкового литерала затронуло тысячи блоков. Это измерение объёма повторной работы. Ускорение по нему вычислить нельзя.

| Независимая правка исходника | Изменился дамп GIMPLE | Изменился ассемблер | Ассемблер разный при том же дампе | Вне функций всё совпало |
|---|---:|---:|---:|---|
| В строке 403 заменить `<=` на `<` | 1 | 1 | 0 | Да |
| В строке 512 вернуть другое значение перечисления | 1 | 1 | 0 | Да |
| В строке 512 добавить условие при возврате | 16 176 | 5 824 | 1 517 | Да |
| В строке 520 заменить одну строковую константу | 2 568 | 2 081 | 831 | Нет |

GIMPLE — промежуточное представление программы в GCC. Сравнивали текст, который печатает GCC, вместе с внутренними номерами. Для ассемблера брали все байты между директивами `.type` и `.size` функции, включая обе строки. Привязка идёт по имени символа. Во всех четырёх вариантах состав и порядок функций сохранились.

Исходный вывод содержал 80 222 805 байтов ассемблера, из них 27 813 555 за пределами функций. Объектный файл занимал 28 144 200 байтов. Даже когда GCC печатает одинаковое промежуточное представление, на итоговый код могут влиять общие счётчики, константы и другие части программы. Само различие текста тоже ничего не доказывает о поведении собранной программы.

Каждую версию собирали из [того же архива и с теми же флагами](../siblings/) на amd64 в выпущенном igcc 0.5.0~exp2 с GCC 16.2 и `-O0`. У всех пяти входов результат прямой компиляции совпал по байтам с раздельной генерацией ассемблера с дампом и сборкой объекта. Сверили объект, зависимости и диагностику. Все правки меняют объект. [Сжатый протокол](results/changes.json.gz) хранит счётчики и хеши. Проверка без компилятора сверяет их и при наличии архива воспроизводит изменения исходника. Для повторного получения самих дампов нужен запуск [compare.py](compare.py).

## Reproduction / Повторение

```sh
dir=next/experiments/functions
python3 -B "$dir/test_changes.py"
python3 -B "$dir/verify_changes.py"
# With the matching upstream archive / С исходным архивом
python3 -B "$dir/verify_changes.py" --archive "$archive"
# Same isolated Debian environment and build plan as ../siblings
python3 -B "$dir/compare.py" /usr/lib/igcc/toolchains/16/bin/g++ "$archive" ./new-report.json
```
