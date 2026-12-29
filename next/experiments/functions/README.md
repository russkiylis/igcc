# How much code changes in a real rebuild?

Two single-expression edits to Qt Creator's `settings.cpp` changed **one assembly function out of 30,706**. Two other edits exposed a serious limitation of reuse based on GCC dumps. In up to 1,517 functions the text of the optimized GIMPLE dump stayed the same while the assembly changed.

This is a measurement of redundant work, not a speedup. Nothing here changes normal igcc builds. [Русский](#сколько-кода-меняется-при-пересборке)

## Experiment

We extracted Qt Creator 16.0.1 from the [same pinned archive and build plan](../siblings/), compiled with the public amd64 igcc 0.5.0~exp2 engine based on GCC 16.2 at `-O0` and made each edit independently. Every row has the same 30,706 symbol names in the same order. A function includes everything between its ELF assembly `.type` and `.size`, inclusive. Unchanged means exactly the same bytes. GCC's GIMPLE text includes its function header, internal numbers and any emitted attributes. We did not strip names, renumber local labels or try to infer semantic equivalence.

| Edit in the Lua plugin | Changed GIMPLE | Changed assembly | Same GIMPLE, changed assembly | Bytes outside functions unchanged |
|---|---:|---:|---:|---|
| Line 403, change `<=` to `<` | 1 | 1 | 0 | Yes |
| Line 512, return `TriState::Enabled` instead of `TriState::Default` | 1 | 1 | 0 | Yes |
| Line 512, select the enum with a condition | 16,176 | 5,824 | 1,517 | Yes |
| Line 520, replace a string literal | 2,568 | 2,081 | 831 | No |

The original assembly was 80,222,805 bytes. Of these, 27,813,555 were outside function blocks. The corresponding object was 28,144,200 bytes. An edit can affect constants, metadata, symbol names and the compiler's global counters. Changed text alone does not imply changed behavior. Matching GIMPLE text alone cannot establish identical assembly.

For each of the five inputs we compared a normal compile with a separate run using `-fdump-tree-optimized`, `-S` and the assembler. The object, dependencies and diagnostics matched in every pair. Each edit produced a different object from the original. [The report](results/changes.json.gz) contains aggregates and hashes. Use [compare.py](compare.py) for the exact changes, byte-level comparison and rerun. The offline verifier checks recorded totals, input and output identities and can reconstruct the four edits from the source archive. It does not regenerate the dumps.

## Can a rebuild skip most of the backend?

A research-only plugin for the published GCC 16.2 engine records the GIMPLE text and assembly offsets of all functions, as well as label ranges, declaration IDs, exception summaries and stack alignment. The next run emits normal code up to and including the first changed function. It then checks the remaining functions and skips expansion and RTL passes only if the checks hold. The harness replaces a single bounded range in the original assembly. It checks the unchanged leading bytes, symbol identity and surrounding directives. A deliberate assembler error in the partial file prevents accidental use outside the harness.

On this file, **eight rebuilds across two supported edits** took a median of **13.42 s instead of 19.86 s**. That includes joining the assembly and producing an object. The first compile took 20.80 s instead of 19.83 s. It retained 135,212,539 bytes for this one source until the temporary directory was deleted. Four pairs per edit alternated the order. Each edit starts from the recorded original. There is no link step. The harness compares every object, dependency list and diagnostic stream with direct GCC and checks full ordinary assembly for the initial input and both accepted edits outside the timed section.

The branch and string edits were refused. Starting the whole compilation again took 30.14 and 30.34 s including those failed attempts. [Full report](results/backend.json.gz) from [the first implementation](https://github.com/russkiylis/igcc/tree/a0e403a13c1eaa190d8ac29bfee3b1c3bf00060f/next/experiments/functions).

A second implementation can **finish the same GCC process if no function has been skipped yet**. Over two pairs the branch took 19.84 s versus 19.86 s for ordinary GCC and the string took 19.88 s versus 19.83 s. We also applied both simple edits together. The second change was found after code had already been omitted. The experiment threw away the incomplete output and ran GCC again, taking 30.40 s versus 19.91 s. A subsequent supported edit again produced the correct object in 13.43 s. [Early and late refusal evidence](results/retry.json.gz).

These results apply to the specified edits only. Other inputs can change global data or diagnostics outside the checked ranges. This experiment never installs a result or participates in a real project build.

# Сколько кода меняется при пересборке?

Взяли тяжёлый файл `settings.cpp` плагина Lua из Qt Creator 16.0.1. Дважды одна маленькая правка меняла ассемблер ровно одной функции из **30 706**. Изменение ветвления и строкового литерала затронуло тысячи блоков. Это измерение объёма повторной работы. Ускорение по нему вычислить нельзя.

| Независимая правка исходника | Изменился дамп GIMPLE | Изменился ассемблер | Ассемблер разный при том же дампе | Вне функций всё совпало |
|---|---:|---:|---:|---|
| В строке 403 заменить `<=` на `<` | 1 | 1 | 0 | Да |
| В строке 512 вернуть `TriState::Enabled` вместо `TriState::Default` | 1 | 1 | 0 | Да |
| В строке 512 добавить условие при возврате | 16 176 | 5 824 | 1 517 | Да |
| В строке 520 заменить одну строковую константу | 2 568 | 2 081 | 831 | Нет |

GIMPLE — промежуточное представление программы в GCC. Сравнивали текст, который печатает GCC, вместе с внутренними номерами. Для ассемблера брали все байты между директивами `.type` и `.size` функции, включая обе строки. Привязка идёт по имени символа. Во всех четырёх вариантах состав и порядок функций сохранились.

Исходный вывод содержал 80 222 805 байтов ассемблера, из них 27 813 555 за пределами функций. Объектный файл занимал 28 144 200 байтов. Даже когда GCC печатает одинаковое промежуточное представление, на итоговый код могут влиять общие счётчики, константы и другие части программы. Само различие текста тоже ничего не доказывает о поведении собранной программы.

Каждую версию собирали из [того же архива и с теми же флагами](../siblings/) на amd64 в выпущенном igcc 0.5.0~exp2 с GCC 16.2 и `-O0`. У всех пяти входов результат прямой компиляции совпал по байтам с раздельной генерацией ассемблера с дампом и сборкой объекта. Сверили объект, зависимости и диагностику. Все правки меняют объект. [Сжатый протокол](results/changes.json.gz) хранит счётчики и хеши. Проверка без компилятора сверяет их и при наличии архива воспроизводит изменения исходника. Для повторного получения самих дампов нужен запуск [compare.py](compare.py).

## Можно ли пропустить генерацию большей части кода?

Опытный плагин для выпущенного движка GCC 16.2 записывает текст GIMPLE, границы ассемблера каждой функции, диапазоны меток и идентификаторов, сведения об исключениях и выравнивании стека. При правке GCC как обычно генерирует код вплоть до первой изменённой функции включительно. Для последующих функций проверяет состояние и пропускает преобразование в RTL и дальнейшую генерацию. Стенд заменяет один проверенный участок в исходном ассемблере. Он сверяет все предыдущие байты, имя символа и директивы вокруг него. Специальная директива в неполном выводе заставит ассемблер выдать ошибку при случайной попытке собрать его отдельно.

Медиана **восьми пересборок с двумя видами правок** составила **13,42 с вместо 19,86 с** с учётом соединения ассемблера и получения объекта. Первая компиляция выросла с 19,83 до 20,80 с. До удаления временного каталога на этот исходник приходилось 135 212 539 байтов сохранённых данных. На каждую правку пришлось четыре пары с чередованием порядка. Каждый раз за основу брали один и тот же оригинал. Линковки не было. При каждом запуске стенд сравнивал с обычной сборкой объект, зависимости и сообщения. Для исходного файла и двух разрешённых изменений отдельно сверил полный ассемблер, вне замера.

Опыт отказался от ускорения для ветвления и строковой константы. Вместе с повторным запуском GCC на них ушло 30,14 и 30,34 с. [Подробный отчёт](results/backend.json.gz) по [первой версии](https://github.com/russkiylis/igcc/tree/a0e403a13c1eaa190d8ac29bfee3b1c3bf00060f/next/experiments/functions).

Во второй версии **GCC продолжает ту же компиляцию, если на момент отказа не пропустил ни одной функции**. По двум парам для ветвления получили 19,84 с против обычных 19,86 с, для строки 19,88 с против 19,83 с. Если изменить сразу и цикл, и возвращаемое значение, второе изменение обнаруживается слишком поздно. Пришлось отбросить неполный результат и снова запустить GCC. На это ушло 30,40 с против 19,91 с. Следующая допустимая правка снова дала верный объект за 13,43 с. [Проверка ранних и поздних отказов](results/retry.json.gz).

Цифры относятся только к указанным правкам. На других входах могут измениться общие данные и предупреждения за пределами проверенных участков. Этот эксперимент не подменяет сборку рабочего проекта и ничего не устанавливает.

## Reproduction / Повторение

```sh
dir=next/experiments/functions
python3 -B "$dir/test_changes.py"
python3 -B "$dir/test_rebuild.py"
python3 -B "$dir/verify_rebuild.py"
python3 -B "$dir/verify_retry.py"
python3 -B "$dir/verify_changes.py"
# With the matching upstream archive / С исходным архивом
python3 -B "$dir/verify_changes.py" --archive "$archive"
# Same isolated Debian environment and build plan as ../siblings
python3 -B "$dir/compare.py" /usr/lib/igcc/toolchains/16/bin/g++ "$archive" ./new-report.json
python3 -B "$dir/rebuild.py" "$archive" ./backend.json --rounds 4
python3 -B "$dir/retry.py" "$archive" ./retry.json --rounds 2
```
