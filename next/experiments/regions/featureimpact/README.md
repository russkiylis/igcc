# Which commands must give up a possible cache hit?

**An additional edit to one C++ source leaves 39 or 40 of the 40 previous candidates in this Qt trace.** A single signature for the whole group would reject all 40 upon detecting any extra input change. The benefit depends on what changed. [По-русски](#какие-команды-потеряют-возможность-взять-результат-из-кеша)

This is a projection from recorded compiler observations. It measures how many candidate commands could survive an additional input change. It does not restore objects, compile the hypothetical edits or establish a wall-time improvement.

## What the recorded trace says

The [Mac cross-compiler experiment](../featuredates/) switched `QT_FEATURE_datestring` in the Unix Qt Creator QmlPuppetCommunication target. Of the 47 expected units, 45 had successful, clean controls. The matching moc output and one Linux platform header were unavailable for the other two. The recorded feature policy admitted 40 of the 45. Three commands had observed the macro and two had visited the selected header twice.

Each row below considers **one more change** after that feature decision. Files sharing one physical identity must be considered together. Each negative search is a single logical observation, so the last row is a sensitivity analysis. One actual file creation can change several search results.

| Additional change | Cases | Keep all 40 | Keep 1–39 | Keep none | Median retained |
| --- | ---: | ---: | ---: | ---: | ---: |
| One source file | 45 | 5 | 40 | 0 | 39 |
| Another header input | 581 | 44 | 88 | 449 | 0 |
| Previously missing search becomes different | 3,918 | 422 | 540 | 2,956 | 0 |

Each source belonged to exactly one command. Editing a source that already required compilation costs no additional hit. Editing a source with an approved candidate removes just that candidate. In contrast, **449 of 581** other header inputs were observed by every command. A reverse index cannot rescue those hits just by reducing the scope of an invalidation.

The [aggregate report](impact.json) covers 161,266 command-to-path references across 4,560 distinct spellings. It contains 627 physical files including the 45 sources and the selected header, 15 directories and 3,918 negative results. Only 123 distinct sets of commands were observed. This makes sharing repeated masks worth testing. Large projects may need sparse lists or compressed bitmaps. The observed distribution on one library does not predict a 9,000-file project.

## Conservative decision rule

1. Bind the exact command, environment, compiler, driver and complete pre-edit evidence to a verified generation. Prove the proposed header transformation independently. A path index can only **remove** candidates.
2. Give each invocation one bit. Index every exact search spelling and depfile path, including failed probes. A path maps to the union of all commands that observed it. Retain the roles, order and filesystem evidence separately for validation.
3. Recheck the whole externally frozen input set. For each changed observation combine the masks of **all** affected spellings. Include aliases for content changes. Subtract the combined mask from the candidate set. A known change isolated to an unrelated command does not invalidate a candidate.
4. If the observation set is incomplete, an unclassified path changed, or command, tool, generator or search semantics cannot be bound, decline reuse. A successful lookup still needs checks of its object and depfile and validation against an independent compiler.

For example, if A and C use `left/config.h`, while B uses `right/config.h`, editing the left header removes A and C. Indexing only basenames loses that precision. If both spellings alias the same physical file, a byte change must remove all three. Looking only at successful includes can miss a newly appearing file. See the [path examples](../featurepaths/) and [assembler inputs](../featureasm/) for cases that require more evidence.

## Verify or reproduce

```sh
lab=next/experiments/regions/featureimpact
python3 -B -Werror -m unittest discover -s "$lab" -v
python3 -B -Werror "$lab/impact.py"
```

The public check recomputes the table totals and checks them against the [original parent report](../featuredates/mac.json.gz) and [independent input counters](../featurebatch/mac.json). In particular, filtering to the 40 candidate commands reproduces 4,089 distinct stat observations, 3,496 negative results and 578 file reads. Their unshared totals include 122,143 negative probes and 18,481 reads.

Full reconstruction requires the original private Mac slot store with its original path identities and frozen inputs. Run `python3 -B -Werror "$lab/impact.py" /path/to/dates1` on that host. It verifies all 45 slot records, trace evidence, product and depfile digests and live input stamps. It compares the bitmask answer to a direct scan for all 4,560 individual spellings. Only aggregates are emitted. The local reconstruction reproduced the public JSON byte for byte.

# Какие команды потеряют возможность взять результат из кеша

**После правки ещё одного исходника C++ в этой библиотеке можно сохранить 39 или 40 из 40 прежних кандидатов.** Если при любом изменении отвергать всю группу, потеряются все 40. Для широко подключаемых заголовков точечный отказ помогает значительно реже.

Это расчёт по настоящим журналам компилятора. Дополнительные правки здесь моделируются. Объекты после таких правок не проверялись компиляцией, выигрыш во времени не измерялся.

В [предыдущем опыте на Mac](../featuredates/) изменили `QT_FEATURE_datestring`. Из 47 единиц успешно проверили 45. Для двух других не хватало подходящего результата moc и системного заголовка Linux. Из 45 команд 40 могли взять готовый результат. Три прочитали макрос, ещё две зашли в заголовок дважды.

| Дополнительное изменение | Случаев | Остались все 40 | Остались 1–39 | Не осталось ни одного | Медиана остатка |
| --- | ---: | ---: | ---: | ---: | ---: |
| Один исходник | 45 | 5 | 40 | 0 | 39 |
| Другой подключаемый файл | 581 | 44 | 88 | 449 | 0 |
| Изменился один отрицательный результат поиска | 3 918 | 422 | 540 | 2 956 | 0 |

Если исходник уже входил в пять обязательных пересборок, его дополнительная правка не отнимает ни одного кандидата. Для остальных исходников теряем ровно один. Но 449 из 581 другого подключаемого файла видели все команды. При изменении такого файла сама карта зависимостей уже не спасёт.

Всего нашли 161 266 ссылок на 4 560 разных путей. Среди них 627 файлов, 15 каталогов и 3 918 неудачных поисков. Получилось 123 разных набора использующих их команд. В последней строке таблицы отдельно оцениваем каждый отрицательный запрос. Появление одного настоящего файла может изменить сразу несколько запросов.

## Как ограничить отказ

Каждой команде даём один бит. Для каждого точного имени в журнале поиска и зависимостях отмечаем все команды, которые его видели. Самостоятельная проверка макроса устанавливает исходный круг кандидатов. Карта путей может только исключать из него команды.

Далее перепроверяем всё неподвижное дерево входов и объединяем маски всех изменившихся наблюдений. Если у файла несколько имён, учитываем каждое из них. Когда неизвестно, полон ли список изменений, затронут генератор или не подтверждены инструменты и пути, вызываем обычный компилятор.

Например, A и C используют `left/config.h`, а B подключает `right/config.h`. Правка первого заголовка исключает A и C. Сравнение только имени `config.h` потеряло бы эту точность. Если же оба пути указывают на один файл, изменение его байтов исключает все три команды. Список только успешных подключений пропустит заголовок, появившийся раньше по порядку поиска. Отдельно проверены [неоднозначные пути](../featurepaths/) и [входы ассемблера](../featureasm/).

[Команды проверки](#verify-or-reproduce) сверяют [публичную сводку](impact.json) с прежними отчётами. Для исходных 40 кандидатов точно восстановились независимые счётчики — 4 089 разных обращений stat, 3 496 отрицательных результатов и 578 прочитанных файлов. Расчёт из приватного хранилища дополнительно проверил все 45 записей и сравнил решение по маскам с прямым обходом команд для каждого из 4 560 имён. Повторный расчёт воспроизвёл JSON до байта.
