# Audit a finished Qt build without editing it

[По-русски](#сверка-сохранённой-сборки-qt)

[The native verifier](audit.py) reads a complete, private [index study](../../featureindex/) after the run has restored the original configuration header. It needs the same absolute directories, image identities, flags, launcher and immutable input tree. Use only the trusted compiler images from that run.

1. Check the canonical group report, reconstruct the compiler invocation from the saved CMake database and check the experiment identity. Query the original compiler drivers for toolchain metadata. Do not run CMake, Ninja, a compilation, the generated consumer or a cache restore.
2. Execute the original `holdout.lookup` on the **unchanged** header. Require the same commands, object digests and normalized depfiles from the selective index. Verify the stored request and each command's feature eligibility against the original index bundle.
3. Compute the recorded feature changes in memory. Apply the original feature rule and the duplicate-content check, then compare the exact candidate sets against the masks and the counts against the native report. For every pair of distinct primary source files, subtract all commands that observed either physical file under any spelling.
4. Inspect the saved products of the last edit. Check each eligible object's digest and compare the full Ninja depfile to the stored depfile with its actual target restored. Other commands may have compiled to different bytes. Verify that every depfile still names its own source and the selected header. Compare the names, order and full bytes of all [GNU archive members](members.py) against the saved objects, including the commands that missed.

**Only the unchanged-header lookup is executed live.** The other combinations are eligibility projections. They do not establish a wall-time improvement. This read-only inspection does not re-execute the executable, reevaluate the Ninja graph or revalidate the original component-by-component path history. Keep the original compiler traces and group report private.

### Debian x86-64 measurements

On the [five-switch study](../../featureindex/RESULTS.md), the live unchanged lookup returned the same 47 payloads as the selective index. The 7,533 names fell into 132 distinct sets of observers. All 47 saved objects matched their archive members in order. The final edit had 44 candidates and all 44 object/depfile pairs matched the cache.

[Format 2 results](v2.json) follow the original order. Four switches had 44 candidates each. With two additional source edits, the projected counts are 42 in 946 pairs, 43 in 132 pairs, and 44 in three pairs. `itemmodel` had zero candidates and all 1,081 pairs stayed at zero. These counts are projections for precisely this target.

[Format 3 results](v3.json) cover a separate `datestring` study at `-j2` in both orders. The individual saved command and payload receipts matched all 41 projected candidates. All 41 final object/depfile pairs and all 47 archive members matched. The unchanged lookup still matched 47 of 47. With two extra source edits the projection yields 39 candidates in 820 pairs, 40 in 246, and 41 in 15. No such additional edits were compiled.

### Run

Use the same arguments as the original study with its **existing** output directory. The `--frozen` flag asserts that all inputs remain stable. Run the tests with Python 3.11 or later.

```sh
lab=next/experiments/regions/featureimpact/native
python3 -B -Werror -m unittest discover -s "$lab" -v
python3 -B -Werror "$lab/audit.py" "$CONTROL" "$TRACE" "$SOURCE" "$WORK" \
  --private "$PRIVATE_QT" --autogen "$AUTOGEN" --launcher "$LAUNCHER" --frozen
```

The command above reads a legacy format 2 report. For format 3, append `--checker "$CHECKER"` with the original `inputs` binary. This file is hashed, never executed. Format 3 binds the study code, checker and payload receipt for every case. Format 2 can only confirm the recorded counts across projected edits.

The numeric result lists source count, unchanged hits, distinct names, distinct masks, one row per recorded edit, the number of verified candidate object/depfile pairs in the final build and the total number of compared archive members. Each edit row lists candidates and a histogram of surviving candidates versus source pairs. Failure produces a negative first number and local verifier line numbers.

# Сверка сохранённой сборки Qt

Проверяем завершённую [серию с индексом](../../featureindex/) в её исходном каталоге. Запускать нужно с теми же путями и инструментами, когда исходный заголовок уже восстановлен. Драйверам GCC передаются только запросы сведений об инструментах. Компиляция, запуск приложения и запись в сборку не нужны.

По базе CMake восстанавливаем ключи команд и сверяем идентификатор эксперимента. Вызываем исходный `holdout.lookup` на **неизменённом** заголовке. Для каждого совпадения требуем тот же исходник, отпечаток объекта и байты зависимостей. Проверяем сохранённый индекс и прогнозируем остальные изменения в памяти. Для каждой пары исходников учитываем все команды, которые видели хотя бы один из физических файлов, включая обращения по другим именам.

Реальный вызов поиска в кеше здесь только один, на исходном заголовке. Для остальных вариантов оцениваем число допустимых попаданий. Время сборки этим способом измерить нельзя. Для кандидатов последней правки проверяем объекты и зависимости, оставшиеся на диске. Для всех команд проверяем наличие собственного исходника и выбранного заголовка в зависимостях. Сверяем имена, порядок и байты каждого объекта в архиве. Поведение программы и граф Ninja заново не проверяются.

В [серии на Debian x86-64](v2.json) при исходном заголовке совпали все 47 результатов. Для 7 533 имён встретились 132 разных набора команд. Проверили содержимое и порядок всех 47 объектов в архиве. Для 44 кандидатов после последней правки совпали сохранённые объекты и файлы зависимостей.

Если к каждой из четырёх правок с 44 кандидатами добавить изменение двух исходников, расчёт даёт 42 кандидата для 946 пар, 43 для 132 пар и 44 для трёх пар. У `itemmodel` изначально не было попаданий, и дополнительная правка не оставляет кандидатов во всех 1 081 сочетаниях.

[Отчёт версии 3](v3.json) относится к отдельной проверке `datestring` с `-j2` и двумя противоположными порядками запуска. Совпала точная привязка к командам и содержимому всех 41 кандидата. Сверили 41 пару объекта и зависимостей и все 47 членов архива. На исходном заголовке снова совпали 47 из 47. При двух дополнительных изменениях исходников прогнозируем 39 кандидатов в 820 парах, 40 в 246 и 41 в 15. Эти дополнительные правки не компилировали.

[Команда запуска](#run) приведена для отчёта версии 2. Для версии 3 добавь `--checker "$CHECKER"` с исходным бинарником `inputs`. Проверяем отпечатки скриптов и бинарника, а также сверяем точный состав выбранных результатов по каждой правке. Для итогов второй версии доступно только сравнение количества совпадений по правкам. Бинарник `inputs` не запускается.

Скрипт выдаёт только числа. Сначала идут количество исходников, попаданий на исходной версии, уникальных путей и масок. Далее для каждой правки указаны число кандидатов и распределение по всем парам исходников. Последние два числа показывают количество сверенных пар объекта и зависимостей из последней сборки и общее количество сверенных объектов в архиве. При отказе выводится отрицательное первое число и номера строк самого проверяющего скрипта.
