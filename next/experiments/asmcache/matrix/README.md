# When changing one ELF symbol index fails

Two C++ edits changed only one external reference in the assembly, yet
[replacing the symbol index](../objects/probe.py) produced the wrong object.
The ordering and lifetime of external symbols mattered.
[По-русски](#по-русски)

### Recorded cases

[The report](results/clang.json.gz) covers 49 pairs compiled by Apple
Clang 21 targeting Linux x86-64. Each version emits five specializations
of a C++17 function template. The [runner](matrix.py) checks the actual COMDAT
signatures and section membership. The edited function can be first,
middle or last. No headers, linking, object execution or timing are involved.

| Profile | Exact | Refused before producing an object | Candidate differed |
| --- | ---: | ---: | ---: |
| -O0 -g0 and variations | 16 | 7 | 3 |
| -O2 -DNDEBUG | 3 | 9 | 0 |
| -O0 -g -gdwarf-5 | 0 | 3 | 6 |
| -O0 -g -gdwarf-4 | 1 | 0 | 0 |
| -O2 -g -gdwarf-5 -DNDEBUG | 0 | 1 | 0 |

Each pair has two sets of controls, direct C++ objects and objects assembled
from the separately emitted assembly. The original assembly goes to Clang.
Only the parser receives the extra space before `@function` that GCC emits.
Both old objects are patched independently with the same proposal code.
Each candidate is checked against its corresponding new object in full.
Both routes had the same categories of outcomes. In all 11 debug cases
the routes produced different objects, including a different order of
`.eh_frame` and `.debug_line`. The remaining **38 pairs** had identical
controls on both sides. Of these, 19 matched, 16 were refused and 3 differed.

* In `first`, changing the first reference altered `.symtab` and the RELA
  section. Both objects had 2,592 bytes. In `drop`, removing the last use
  of a symbol altered `.strtab` and `.symtab` and shrank the file by 48 bytes.
  Both used `-fno-addrsig`. The assembly outside the function was identical.
  In `first-seen` and `drop-seen`, another template loaded both symbols earlier
  and both results matched. In `neighbor`, other functions also changed.
* In `calls`, the field offsets at the three positions were 1,332, 1,428
  and 1,524 at -O0, and 1,188, 1,284 and 1,380 at -O2. All six matched.
  At -O2 other inputs moved references into a table or reused a load, and
  the rule refused them. Cases with 2, 31 and 32 loads passed. A single
  load, 33 loads, weak binding and mixed visibility triggered refusals.
* At DWARF 5 the 16-byte source checksum from `.file` explained the entire
  difference in `.debug_line`. Updating just the reference left stale data
  when that directive was outside the selected body.

Requiring matching controls, unchanged assembly elsewhere and both symbols
already loaded before the edit retained 19 pairs, all exact in this sample.
This retrospective filter needs both new controls. It provides no proof
of a safe shortcut for GCC or GNU as, and no estimate of project hit rates.

### GNU 16.2 results on Linux x86-64

For the same 49 synthetic pairs, the [local GNU verifier](gnu.py) reported
**28 exact matches, 18 refusals and 3 mismatches** for each route, direct
compilation and assembly from a separately emitted stream. The following
breakdown uses the stream route. The GNU report and checksum stayed on
the PC. The archived Clang report above is a separate run.

| Profile | Exact | Refused | Candidate differed |
| --- | ---: | ---: | ---: |
| `base` · -O0 -g0 and variations | 18 | 5 | 3 |
| `debug` · -O0 -g -gdwarf-5 | 9 | 0 | 0 |
| `debug4` · -O0 -g -gdwarf-4 | 1 | 0 | 0 |
| `release` · -O2 -DNDEBUG | 0 | 12 | 0 |
| `reldeb` · -O2 -g -gdwarf-5 -DNDEBUG | 0 | 1 | 0 |

The three mismatches were `drop`, `first` and `neighbor`. Two persisted
even when the rest of the assembly was identical. All 13 optimized cases
were refused before a candidate was produced.

| Cumulative checks | Pairs | Exact | Refused | Candidate differed |
| --- | ---: | ---: | ---: | ---: |
| Direct and stream controls agree before and after the edit | 48 | 27 | 18 | 3 |
| Assembly outside the selected function also agrees | 45 | 27 | 16 | 2 |
| Both symbols were also loaded before the changed reference | 27 | 27 | 0 | 0 |

The last check is evaluated only for proposals that reached the comparison
stage. Refused cases cannot enter that row. These 27 matches describe a
subset selected after compiling both versions. They give no prospective
acceptance guarantee.

### Reproduce

Use Python 3.11+. The first command checks the saved report, its
[uncompressed SHA-256](results/clang.sha256), input identities and outcomes
without running a compiler. The second requires `clang++` with the Linux
x86-64 target and writes a fresh report. Compiler versions may change the
assembly shape. Neither command modifies the [original probe](../objects/).

```bash
m=next/experiments/asmcache/matrix/matrix.py
python3 -B "$m"
out=$(mktemp -d)
python3 -B "$m" --run "$out/clang.json.gz"
```

### Independent checks and GNU reproduction

[The index tests](test_matrix.py) read the symbol table, COMDAT membership
and RELA records directly from the four small Clang controls. In `first`
the old and new symbols exchanged indices 10 and 12. Thus the first
reference kept index 10 while its name changed. In `drop` the old symbol
disappeared. Reordering section headers or RELA records on both sides
preserved the outcomes. Reordering just the new file prevented byte equality.
Negative tests also cover corrupted references and missing group membership.

For [GNU 16.2](gnu.py) on Debian x86-64 use the commands below from the
repository root. Only the optional first command needs Clang. The GNU runner
uses the same 49 source pairs, omits Clang's `-fno-addrsig` and checks
direct compilation and assembly separately. Set `--driver /path/to/g++`
on the run command if the compiler is outside the default toolchain.
Reports and checksums stay in the chosen directory. The three counts
are exact matches, refusals and mismatches, in that order.

```bash
d=next/experiments/asmcache/matrix
python3 -B -Werror "$d/test_matrix.py"
out=$(mktemp -d)
python3 -B -Werror "$d/gnu.py" --run "$out/gnu.json.gz"
python3 -B -Werror "$d/gnu.py" --check "$out/gnu.json.gz"
```

## По-русски

В двух примерах менялась одна ссылка и весь ассемблер за пределами
функции совпадал. Замены индекса символа всё равно оказалось недостаточно.

[Проверка](matrix.py) охватывает 49 пар с пятью специализациями шаблона
в отдельных группах COMDAT. Apple Clang 21 создавал ELF для Linux x86-64.
Сравнивались все байты двух независимых вариантов, прямой компиляции
и сборки из отдельно полученного ассемблера. Сводка приведена
[в таблице](#recorded-cases). Во всех 11 отладочных парах способы сборки
разошлись, в частности по порядку `.eh_frame` и `.debug_line`. В оставшихся
**38 парах** контрольные объекты совпали для обеих версий. Из них 19 замен
дали точное совпадение, 16 закончились ранним отказом, ещё 3 дали неверный
объект при полном сравнении.

* В `first` меняется первая ссылка, а вместе с ней порядок символов
  и содержимое секции RELA. Размер остаётся 2 592 байта. В `drop` исчезает
  последнее обращение, меняются таблицы символов и строк, размер уменьшается
  на 48 байт. В обоих случаях использован `-fno-addrsig`. Если соседняя
  специализация уже загрузила оба символа, оба варианта проходят.
  В третьем случае `neighbor` изменились и другие тела.
* В `calls` замена сработала в первой, средней и последней функциях
  как при -O0, так и при -O2. На других входах -O2 мог перенести адреса
  в таблицу или использовать одну загрузку несколько раз. Это привело
  к отказам. Сработали примеры с 2, 31 и 32 ссылками. С одной и 33 ссылками,
  слабой привязкой или разной видимостью получен отказ.
* Для DWARF 5 замена 16-байтового поля контрольной суммы файла из `.file`
  точно объяснила всё отличие `.debug_line`. Если директива находилась за
  пределами тела, попытка заменить только ссылку оставляла старую сумму.

После проверки обоих контролей, неизменности остального ассемблера и
предыдущих загрузок обоих символов осталось 19 точных совпадений из 19.
Это разбор уже полученных результатов. Для предварительного решения
о пропуске сборки и переноса на GNU as нужны отдельные доказательства.
По этому набору нельзя оценивать частоту попаданий в проекте.

### Результаты GNU 16.2 на Linux x86-64

Для тех же 49 синтетических пар [локальная проверка GNU](gnu.py) дала
**28 точных совпадений, 18 отказов и 3 расхождения** как при прямой
компиляции, так и при сборке отдельно выданного ассемблера. Подробные
числа ниже относятся ко второму способу. Отчёт GNU и контрольная сумма
остались на ПК. В архиве выше хранится отдельный прогон Clang.

| Режим | Совпало | Отказ | Получен иной объект |
| --- | ---: | ---: | ---: |
| `base` · -O0 -g0 и вариации | 18 | 5 | 3 |
| `debug` · -O0 -g -gdwarf-5 | 9 | 0 | 0 |
| `debug4` · -O0 -g -gdwarf-4 | 1 | 0 | 0 |
| `release` · -O2 -DNDEBUG | 0 | 12 | 0 |
| `reldeb` · -O2 -g -gdwarf-5 -DNDEBUG | 0 | 1 | 0 |

Неверные объекты получены в `drop`, `first` и `neighbor`. Два расхождения
сохранились даже при полном совпадении ассемблера за пределами выбранной
функции. Во всех 13 парах с оптимизацией проверка остановила замену
до создания объекта.

| Последовательно добавляемые условия | Пар | Совпало | Отказ | Иной объект |
| --- | ---: | ---: | ---: | ---: |
| Оба способа сборки совпали до и после правки | 48 | 27 | 18 | 3 |
| Совпал также ассемблер за пределами функции | 45 | 27 | 16 | 2 |
| Оба символа уже загружались до изменённой ссылки | 27 | 27 | 0 | 0 |

Последнее условие проверяется только для вариантов, дошедших до сравнения
объектов. Ранние отказы туда попасть не могут. Все 27 совпадений относятся
к подмножеству, выделенному после сборки обеих версий. Это ограничивает
применимость результата для предварительного решения о замене.

### Как повторить

[Первая команда](#reproduce) проверяет сохранённый отчёт без компилятора.
Вторая запускает весь опыт с `clang++` и записывает результат отдельно.
Линковка, запуск машинного кода и замеры времени не выполняются.

[Независимая проверка](test_matrix.py) читает номера символов, состав
COMDAT и записи RELA прямо из ELF. В варианте `first` индексы 10 и 12
поменялись местами. Первая ссылка сохранила индекс 10 при смене имени.
В `drop` старый символ исчез. При перестановке заголовков секций или
записей RELA с обеих сторон выводы сохранились. Односторонняя перестановка
нарушила побайтовое совпадение.

[Команды для Debian x86-64](#independent-checks-and-gnu-reproduction)
запускаются из корня репозитория. Первая проверка требует Clang и для
GNU необязательна. [Сценарий GNU](gnu.py) использует G++ 16.2 и те же
49 пар без флага Clang `-fno-addrsig`. При необходимости укажи путь
к компилятору через `--driver`. Режим `--run` создаёт новый отчёт и
соседний файл контрольной суммы, `--check` проверяет их без компилятора.
Вывод содержит числа совпадений, отказов и расхождений в этом порядке.
