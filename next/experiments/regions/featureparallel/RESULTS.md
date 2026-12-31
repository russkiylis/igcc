# Rebuilding 47 Qt Creator objects through the final link

**4.60× at two jobs, 2.08× at twelve.** A warm cache restored 41 objects and their dependencies after one Qt feature flag changed. Each side built the same archive and runnable executable. [По-русски](#по-русски) · [Reproduce](README.md#reproduce)

```text
QT_FEATURE_datestring   ·   seconds   ·   lower is faster

 -j2   GCC 16.2  █████████████████████████████▌  29.50
       cache     ██████▍                          6.41

-j12   GCC 16.2  █████████▍                       9.37
       cache     ████▌                            4.50
```

| Edited inputs | Jobs | GCC median | Cache median | Median paired speedup | Faster pairs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Header | 2 | 29.503 s | 6.414 s | 4.600× | 2/2 |
| Header | 12 | 9.370 s | 4.495 s | 2.084× | 2/2 |
| Header + source | 2 | 29.474 s | 6.409 s | 4.599× | 2/2 |
| Header + source | 12 | 9.346 s | 4.526 s | 2.065× | 2/2 |

Qt Creator 16.0.1 QmlPuppetCommunication, Qt 6.8.2, Linux x86-64, Ryzen 5 3600, GCC 16.2.0, GNU ar and mold. Two paired trials with reversed order, no PCH or unity. Both scenarios changed the same header. The second also changed the return count from 1 to 7 inside a source file already among the six misses. Warm time includes lookup, compilation, restores, archive creation and linking. The executable returned the intended count in each trial. The verifier compared all object and dependency bytes as well as the final library and executable against the control.

[One compiler process accounts for almost the entire compile phase](CRITICAL.md). At twelve jobs the cache still wins in absolute time. Its advantage narrows because GCC ran twelve overlapping compiles while the cache had only six to run. Initial population took 9.770 s for compilation and storage at twelve jobs, with a separate 9.172 s control. The initial cache occupied 63,863,595 bytes. Neither initial run included the final link. This is an experimental scheduler for a fixed module. It measures warm shared-header edits, with no claim about arbitrary edits or the installed compiler.

## По-русски

**После правки заголовка на двух потоках пересборка ускорилась в 4,60 раза, на двенадцати в 2,08 раза.** Кеш вернул 41 объектный файл вместе с зависимостями. Для оставшихся шести вызвали компилятор. На двенадцати потоках итоговое время меньше, хотя относительный выигрыш скромнее. Обычный GCC смог одновременно запустить двенадцать компиляций. Кешу для всей работы понадобилось только шесть.

[Одна компиляция заняла почти всё время работы с объектными файлами](CRITICAL.md#что-ограничивает-пересборку-при-12-задачах). Проверили модуль QmlPuppetCommunication из Qt Creator 16.0.1 с Qt 6.8.2 на Ryzen 5 3600, Linux x86-64, GCC 16.2.0, GNU ar и mold. Отключены PCH и unity. Время включает поиск, компиляцию, восстановление файлов, создание архива и компоновку. Совпали все 47 пар объектных файлов и зависимостей, статическая библиотека и исполняемый файл. Программа вернула ожидаемое значение в каждой попытке.

В верхней таблице первые две строки показывают смену флага в заголовке, последние две включают дополнительную правку в `InputEventCommand`. Возвращаемое число выросло с 1 до 7. Этот файл уже входил в шесть промахов. По два парных замера с перестановкой порядка дают первый ориентир. Первичное заполнение на двенадцати потоках заняло 9,770 с, отдельная контрольная компиляция 9,172 с. Оба времени без финальной линковки. Кеш занял 63 863 595 байт.

Это [опыт с отдельным сценарием сборки](README.md#как-повторить-и-читать-цифры) на одном модуле и с прогретым кешем. При сборке с нуля, правке только одного `.cpp` или установке обычного пакета igcc такие цифры ожидать нельзя.

## Paired timings · Время каждой пары

Elapsed seconds by pair, listed as GCC / cache. Within each scenario the four job limits ran in the order 2, 12, 12, 2. The first pair per limit started with GCC, the second started with the cache. These are measured totals from a verified local run. The full build directories and private traces stay on the test machine.

| Edit | Jobs | Pair 1 · GCC / cache | Pair 2 · GCC / cache |
| --- | ---: | ---: | ---: |
| Header | 2 | 29.523596467 / 6.383156637 | 29.482374240 / 6.445646129 |
| Header | 12 | 9.374351173 / 4.477113431 | 9.365104978 / 4.513498235 |
| Header + source | 2 | 29.488430706 / 6.387890613 | 29.459714535 / 6.430430435 |
| Header + source | 12 | 9.351802646 / 4.497980095 | 9.339685338 / 4.554435476 |
