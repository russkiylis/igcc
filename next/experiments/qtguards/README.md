# Sharing Qt private headers across real edits

**Twelve Qt Quick Templates objects and six individual edits took 34.99 s in the guarded prototype and 41.87 s in lab4.** The new path shared the initial work on all twelve commands. It is selectable with `--guards` in [lab5](../../headers/), which includes further changes. [По-русски](#по-русски) · [Measurements](results/)

| Debug, Ninja -j2 | Clean archive | Six edits combined | Whole session |
|---|---:|---:|---:|
| GNU 16.2 | 35.775 s | 34.697 s | 70.564 s |
| ig++ exp2 | 25.293 s | 24.830 s | 50.050 s |
| lab4 | 25.563 s | 16.223 s | 41.870 s |
| Guarded prototype | 20.967 s | 13.910 s | 34.991 s |

The first build uses the [pinned Qt files](../guarded/qt_inputs.py). Each subsequent build changes one line in BusyIndicator or ProgressBar. Ninja must rebuild exactly one object and the static archive. We compare the bytes of all twelve objects and the archive at each step. This is a subset of Qt, without a final executable link. Each column is a separate median of four balanced runs. The total includes session close. CMake configuration is outside the clock. No PCH, unity build or object cache.

The planner recognizes a source starting with its own `.h` or `_p.h` and headers with an initial `#ifndef`, matching empty definition and common first include. Different guard names are only a *planning* match. The compiler must approve the switch. If the prefix changes or a macro was observed, reuse can be declined. We also combined the [include path correction](../search/) in both orders and required the same source bytes.

A second test uses two hard links to an identical header in different directories. Switching a symlink changes the resolution of its relative include. The program must return 14, 14, 42, 43, 45, 48, 56 and 50 over the eight steps. Both suffixes, ordinary compilation, reuse and reuse with an independent check give 48 executions. The separate checked Qt run took 82.01 s. Keep verification on while trying a new workload.

~~~sh
python3 -B test_qtguards.py
python3 -B verify_qtguards.py
~~~

## По-русски

**На 12 файлах Qt Quick Templates и шести правках получили 34,99 с вместо 41,87 с у lab4.** Время чистой сборки сократилось с 25,56 до 20,97 с, сумма шести правок с 16,22 до 13,91 с. В таблице выше медианы четырёх повторов. В полное время входит закрытие сессии. Измеряли сборку статической библиотеки с `-j2` без PCH и кеша. Линковки приложения здесь нет.

У каждого файла свой заголовок и своё имя защитного макроса. Если дальше подключается один общий заголовок, часть разбора можно сделать один раз. Планировщик находит кандидатов, а компилятор проверяет возможность повторного использования. В [lab5](../../headers/#по-русски) этот режим включается флагом `--guards`. Дальнейшие изменения проверены отдельно.

После каждой правки BusyIndicator или ProgressBar сравнивали все объектные файлы и архив побайтово. Ещё 48 запусков небольшой программы проверили смену макроса и перенаправление ссылки. Даже при одинаковом содержимом заголовка смена каталога меняет смысл вложенного `#include`. В отдельном прогоне с независимой перепроверкой сборка и правки заняли 82,01 с. Для первой пробы на своём проекте стоит включить `--check`.
