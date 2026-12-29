# Can two specific Qt edits generalize?

**Only four of the six first edits matched an independent compilation.** The [fast result on one large file](../concurrent/) does not establish a safe incremental compiler. This second sample includes eight other translation units. [По-русски](#по-русски)

The first pass looked for a small set of source edits without timing any modified program. Out of 25 syntactic choices, 15 had a unique typed C++ expression, 13 mapped to a late GCC statement and six files had any choice at all. A second pass took the first eligible site in each file, in line order. Each candidate was compared against the full compiler in the **same directory**. The two runs used different temporary roots.

| Input | All mapped lines | First edit against full compilation |
|---|---|---|
| sdktool main | 86 | identical |
| addkitoperation | 98, 249 | identical |
| findkeyoperation | 35, 119, 132, 134 | identical |
| getoperation | 34, 137 | different object |
| rmdeviceoperation | 39, 82, 84 | identical |
| QtConcurrent task test | 167 | different object |
| lexer, messagemanager | none | no candidate |

All changed inputs compiled without diagnostics. Both mismatches involved `<` followed by an integer literal, a count compared with 2 and a loop index compared with 10. The dependency lists matched. Object inequality alone does not establish a changed program result. No speed claim for this sample. The test uses the [constexpr guard](../constant_use/) and predates the [forced-inline check](../copied_body/).

The archived [screen](results/screen.json.gz) and [edits](results/edits.json.gz) pin the Qt inputs and the original options. All commands appended `-O0 -g0` to stay within the prototype's scope. Check the reports with `python3 -B verify_sites.py` and the scanner with `python3 -B test_sites.py`. On the [Qt experiment image](../), run `python3 -B measure_sites.py ARCHIVE TASK_SOURCE new.json.gz --edits`. Omit `--edits` for the independent screen.

## По-русски

**Из шести первых правок четыре дали те же объектные файлы, что и обычная сборка.** Взяли ещё восемь файлов Qt. Среди 25 правок по тексту для 15 нашлось однозначное выражение C++, для 13 удалось найти соответствующую инструкцию в GCC. В двух файлах не подошло ничего.

Во втором прогоне проверили по одной правке на файл, всегда первой по номеру строки. В `getoperation.cpp` и в тесте QtConcurrent объектные файлы отличались от обычной компиляции. В обоих случаях справа от `<` было число. Зависимости совпали, диагностик не было. По одним байтам пока нельзя судить о поведении программы. Скорость на этой выборке не заявляем. Для всех входов явно добавили `-O0 -g0`.
