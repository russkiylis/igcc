# Five new edits to QtCore

[По-русски](#по-русски) · [Run the experiment](README.md) · [Nanoseconds per case](sample.json)

**47.767 s → 20.808 s in total (2.30×)** on a 47-object Qt Creator target. Four cases accelerated. In all four the reference outputs were identical to the unedited build. **The one edit that changed outputs in this sample made the cached build 3.2% slower.** This is a test of five switches in one header. It gives no estimate of how often a real developer will see these cases.

On Debian x86-64, GNU 16.2, Qt 6.8.2, C++20 Debug, Ninja `-j12`, no PCH. One pair per row. Only rows 1–5 count in the total. The first three are calibration controls. `changed` is 1 when GCC produced different outputs after the edit. Hits count restored objects out of 47. Times in seconds include archiving and linking.

| # | QT_FEATURE_ suffix or touch | First | Hits | Changed | GCC | Batch | GCC / batch |
|---|---|---|---:|---:|---:|---:|---:|
| – | `touch` | gcc | 47 | 0 | 9.5375 | 1.2500 | 7.630× |
| – | `permissions` | batch | 41 | 0 | 9.5530 | 4.6025 | 2.076× |
| – | `datestring` | gcc | 41 | 1 | 9.4675 | 4.5978 | 2.059× |
| 1 | `filesystemwatcher` | gcc | 44 | 0 | 9.5913 | 2.7430 | 3.497× |
| 2 | `cxx11_future` | batch | 44 | 0 | 9.4865 | 2.7337 | 3.470× |
| 3 | `timezone` | gcc | 44 | 0 | 9.5201 | 2.7459 | 3.467× |
| 4 | `itemmodel` | batch | 0 | 1 | 9.5563 | 9.8576 | 0.969× |
| 5 | `transposeproxymodel` | gcc | 44 | 0 | 9.6127 | 2.7276 | 3.524× |

The median of the five ratios is **3.47×**. The ratio of sums weights the slow miss more heavily. A hit needs positive evidence for that file. Where a macro was observed, GCC runs even when the generated object turns out identical.

### Selection and checks

* The runner fingerprint was frozen at `8ca92d8e77e53c9f…` before the five cases. All eight original pairs passed the [report verifier](verify_holdout.py) with the same fixture fingerprint `f0db08c28d247b1d…`. Each pair rebuilt the unedited graph independently, then restored the starting state between sides. The graph and recorded outputs matched the uninstrumented GCC control, including depfiles, archive order and the linked consumer.
* The [existing Mac inventory](../featurewide/mac.json.gz) includes earlier observations. Use only the names in `inventory` with value `["qtcore-config.h", 1]`. Exclude `permissions` and `datestring`. Sort the remaining 39 by ascending SHA-256 of UTF-8 `igcc-16.2-qt6-sample-1:QT_FEATURE_<name>`. Take the first five, alternating GCC-first and cache-first. [The unit test](test_sample.py) reproduces the selection and arithmetic. This is a new end-to-end sample on a familiar fixture.
* The published table is an aggregate. Source trees, absolute paths, per-command traces and objects stay local. The test of the table cannot independently establish byte identity. Run the full checker on each newly generated report. The [timing protocol](README.md#what-gets-measured) excludes the cost of seeding, controls and verification. The cache is read-only during the measured edits.

## По-русски

**47,767 → 20,808 с суммарно, ускорение в 2,30 раза.** Взяли пять заранее выбранных флагов QtCore. Каждый меняли отдельно и перестраивали библиотеку из Qt Creator с небольшой программой. Во всех четырёх выигрышных случаях содержимое заголовка изменилось, а результат обычной сборки остался тем же. Изменение `itemmodel` повлияло на результат. Понадобились все 47 компиляций, на проверку кеша ушло лишнее время. Итог на 3,2% медленнее GCC.

В таблице выше первые три строки служат для калибровки. У `touch` поменялась только дата заголовка. У `datestring` изменились выходные файлы, удалось вернуть из кеша 41 объект. В итог вошли только строки 1–5. В столбце First указано, кто запускался первым. Hits показывает число восстановленных объектов, Changed — отличие результата GCC от исходной сборки. Время указано в секундах. Медиана пяти отношений равна 3,47. В суммарном времени дорогой промах весит больше.

Порядок фиксирует [тест выборки](test_sample.py). Он восстанавливает пять имён из 39 и проверяет арифметику по [опубликованным значениям](sample.json). Проверка самих объектов, зависимостей, архива и программы выполняется на стенде, отдельно от замера. На каждое изменение здесь приходится одна пара. Это исследование одной библиотеки, одного заголовка и уже заполненного кеша. В обычном `ig++` такого режима пока нет.
