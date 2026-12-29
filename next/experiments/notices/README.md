# Reuse C++ headers across different copyright notices

**Eight unmodified Qt Quick Templates files compiled in 28.71 s with sharing and 34.95 s with the same compiler in separate processes.** Both include the initial parser setup where applicable. The files have matching includes but different copyright lines. The prototype keeps the text intact. [По-русски](#по-русски) · [Recorded trials](results/)

| Debug, one job | Original GNU 16.2 | ig++ exp2 | Separate processes | Shared headers |
|---|---:|---:|---:|---:|
| Four files using Pane | 22.974 s | 15.872 s | 16.976 s | 13.751 s |
| Four files using Container | 24.463 s | 16.877 s | 17.988 s | 14.906 s |
| Median total across four rotations | 47.403 s | 33.026 s | 34.948 s | 28.708 s |

Each column uses the same two groups, pre-generated Qt 6.8.2 inputs, flags and GCC driver. We changed the order each round. The total is the median of per-round totals. It includes compilation and assembly on one Ryzen 5 3600 without a PCH or an object cache. It excludes moc generation and linking. This [trial compiler](generate.py) extends the corrected [file tracker](../qtguards/rebase.py). It differs from the separate combined compiler with the ordinary and guarded paths side by side.

### Why diagnostics matter

The [matcher](notice.inc) only accepts differences in corresponding single-line `// Copyright (C) ...` comments with printable ASCII, fewer than 100 bytes and no backslash, question mark or trailing space. Line counts must match. Other lines still require an exact match. GCC retains the actual paths, text and macro names.

The first attempt exposed an older bug. After changing a short guard to a longer one, GCC warned about a redefinition and pointed to the right line, but underlined the original token width. The object and dependency checks alone missed it. The [range correction](define.inc) checks the previous range, calculates the end of the new name using the line map, and checks the result again. An unrepresentable location rejects reuse.

The [diagnostic checks](notice_cases.py) cover 184 requests across two header suffixes and C++98, 20, 23 and 26. Of these, 96 completed successfully, eight intentionally failed and 80 declined reuse. The first 104 matched the separate compiler and exp2 on status, diagnostics and available products. Refusals are counted separately.

### Estimate the scope

On the [recorded Qt database](../../review/QT-GROUPS.md), the stricter predicate found 483 individual candidates in 80 groups. Recognizing these notices raised the count to 629 in 101 groups. These two counts concern formerly individual files only. The [combined planner](../../headers/COVERAGE.md) also has to resolve overlaps with existing groups.

Run `python3 -B test_notices.py`, `python3 -B verify_notices.py` and `python3 -B reach.py` here to check the records. The separate [pilot](results/screen.json.gz) is excluded from the table.

## По-русски

**Восемь исходников Qt Quick Templates с общими заголовками собрались за 28,71 с.** В отдельных процессах тот же компилятор потратил 34,95 с. Обычный ig++ exp2 справился за 33,03 с, исходный GCC 16.2 за 47,40 с. В таблице приведены медианы четырёх раундов с разным порядком запуска. Один поток, Debug, без PCH, кеша объектов и линковки. Подготовку общего состояния учитывали. Генерация moc прошла до замера.

В начале нескольких файлов отличаются строки с указанием авторов. Новый вариант допускает различия в таких комментариях на одинаковых строках. Длина строки меньше ста байт, допустимы печатные символы ASCII с дополнительными ограничениями. Исходный текст сохраняется.

Проверка показала, почему важны и тексты предупреждений. При повторном определении макроса GCC указал правильную строку, но подчеркнул столько символов, сколько было в предыдущем имени. Объектный файл и зависимости совпадали. Теперь при смене имени проверяем обе границы и заново вычисляем конец выделения. Если диапазон определить нельзя, повторное использование отменяется.

Из 184 проверок с заголовками `.h` и `_p.h` в режимах C++98, 20, 23 и 26 успешно скомпилировались 96, ещё восемь выдали ожидаемую ошибку. Во всех 104 случаях совпали код выхода, диагностика и доступные результаты. В 80 случаях компилятор отказался использовать предыдущее состояние.

На сохранённой базе Qt среди файлов, которые раньше можно было разбирать только по отдельности, нашлось 629 кандидатов вместо 483. Итоговую группировку вместе с другими режимами проверили [отдельно](../../headers/COVERAGE.md#по-русски).
