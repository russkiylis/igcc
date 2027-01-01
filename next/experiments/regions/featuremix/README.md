# Keep valid objects through a mixed C++ and Qt edit

[По-русски](#по-русски) · [Paired measurements](results.json) · [Prior index](../featureindex/) · [Native grouping](../featureimpact/groups/)

**29.63 s → 6.74 s** with two jobs, **9.50 s → 4.28 s** with twelve. This experiment changes a Qt configuration switch and the body of a function called by the executable. Of the 47 Qt Creator compilation commands, 40 reused their original outputs. The old, whole-graph index lost all 40 hits.

~~~text
QmlPuppetCommunication · two jobs · same header and .cpp edit
GCC 16.2            ████████████████████████  29.63 s
Whole-graph index   ████████████████████████  29.88 s
Selective index     █████                      6.74 s
~~~

These are two opposite orders per case on one Ryzen 5 3600, Debian amd64, Qt 6.8.2 and a fixed GCC 16.2 driver. All arms use CMake, Ninja, GNU C++20, `-O0 -g`, the same pass-through launcher and mold, without PCH, unity, an additional object cache or a persistent parser. The project is the Unix set of 46 Qt Creator sources and one generated moc unit, plus a precompiled test consumer object. This is a private test fixture. The downloadable compiler does not enable the experiment.

| Edit | Jobs | Changed objects | Hits | GCC s | Whole graph s | Selective s | Paired ratio |
|---|---:|---:|---:|---:|---:|---:|---:|
| `QT_FEATURE_datestring` and `TokenCommand::tokenNumber` | 2 | 3 | 40 | 29.628 | 29.882 | 6.740 | 4.40× |
| Same edit | 12 | 3 | 40 | 9.503 | 9.747 | 4.275 | 2.22× |
| Switch alone | 12 | 2 | 41 | 9.467 | 4.111 | 4.131 | 2.29× |
| Touch the shared header and edit the function | 12 | 1 | 46 | 9.576 | 9.808 | 1.938 | 4.94× |

Touching a header in the final row really forced all 47 compile edges. For an isolated source edit Ninja normally schedules just one compile. That row cannot predict the gain on an ordinary one-file save. The old index is slightly cheaper for the switch alone. The new one pays off when additional changes would invalidate unrelated entries.

### Checks and costs

The index freezes the exact command order and groups 7,533 positive and negative path spellings by their users and timestamp roles into 166 groups. It derives the permitted switches before any edit. A difference removes the commands using that group. Missing evidence, an unknown action, a rejected helper or an untrusted snapshot cannot grant a hit. Expected hit counts are not inputs to lookup.

The measured interval covers cache setup, validation, all Ninja work, the archive and the link. The GCC arm starts just before Ninja. After timing, check all object and dependency bytes, the exact archive and every member, the executable, its output, the dependency graph and the next no-op Ninja run. The edited token must change from 29 to 36, and an independent per-command replay must agree on the identity of every restored object and dependency pair. Either arm may run first. The table reports medians of elapsed times and the median of paired ratios.

| Jobs | Original GCC s | Traced build s | Seal s | New index s | Extra s |
|---|---:|---:|---:|---:|---:|
| 2 | 29.622 | 31.966 | 0.092 | 0.964 | 3.399 |
| 12 | 9.536 | 10.764 | 0.092 | 0.982 | 2.302 |

The extra column compares recording, sealing and indexing with one original build, using unrounded times. The experiment also requires a separate original build to verify the seed. Include that cost for an actual first session. Both indexes are built for the comparison. Timing arrays in [results.json](results.json) are total, setup and lookup nanoseconds followed by hits. Lookup is included in setup, which is included in total. The second round runs the arms in reverse.

### Reproduce on the frozen Debian fixture

Prepare the [CMake fixture](../featureninja/), a private writable parent directory, the launcher, the matching tracer and both native validators. Keep all other inputs, tools, mounts and generated sources immutable. `--frozen` asserts an external guarantee. The experiment makes its own copy of the source directory and Qt headers before any edit. Only use a fresh, disposable working directory.

~~~sh
r=next/experiments/regions
python3 -B -Werror -m unittest discover -s "$r/featuremix"
python3 -B -Werror "$r/featuremix/results.py"
mkdir /work/helpers
PYTHONPATH="$r/featureimpact/groups" python3 -B -c \
  'import groups, pathlib; groups.build(pathlib.Path("/work/helpers"))'
out=/work/mixed-twelve
set -- mixed flag touch-body
python3 -B -Werror "$r/featuremix/run_mix.py" \
  /usr/lib/igcc/toolchains/16/bin/g++ /work/feature1/cxx /work/regions-qt "$out" \
  --private /work/qthdr1/root --autogen /work/feature-auto1 \
  --launcher /work/dist/lab6-1/unpacked/usr/bin/igcc-lab-launch \
  --checker /work/helpers/inputs --group-checker /work/helpers/groups \
  --frozen --jobs 12 --pairs 2 --edits "$@"
python3 -B -Werror "$r/featuremix/verify_mix.py" "$out/mix.json" \
  /work/helpers/inputs /work/helpers/groups --jobs 12 --pairs 2 --edits "$@"
~~~

For the other run use a new path, `set -- mixed` and `--jobs 2` for both commands. Keep the private cache and raw reports local. The public timing counters can reproduce the arithmetic only.

## По-русски

**Две правки за раз, заголовок Qt и тело функции.** Старый индекс при изменении дополнительного файла терял попадания для всей библиотеки. Новый связывает каждую из 7 533 записей о путях с теми командами, которые её использовали. Получилось 166 групп. При несовпадении мы исключаем только затронутые команды. Сначала проверяем, что разрешено пропустить по истории макросов, затем отбрасываем результаты с изменившимися зависимостями.

В таблице сверху приведены два прогона в противоположном порядке. Для модуля Qt Creator из 47 файлов на Ryzen 5 3600 без PCH удалось повторно использовать 40 объектов. На двух потоках полная пересборка после правки заняла 6,74 с вместо 29,63 с, на двенадцати 4,28 с вместо 9,50 с. Время включает проверку кеша, запуск Ninja, архив и линковку. При одной только правке флага оба индекса дали примерно одинаковое время. В последней строке менялось время записи общего заголовка. Обычная правка только одного `.cpp` не заставляет Ninja компилировать все 47 файлов.

Чтобы убедиться в результате, сравниваем каждый объект, список зависимостей, архив и его содержимое, программу, её вывод и граф сборки. Значение, которое видит программа, должно измениться с 29 на 36. Повторный запуск Ninja не должен ничего пересобирать. Дополнительно сверяем все попадания с отдельной проверкой каждой команды.

Первая запись кеша вместе с индексом добавила 3,40 с при двух потоках и 2,30 с при двенадцати. Для контроля первой записи проводим ещё одну обычную сборку. Эти расходы учитываются отдельно от пересборок. Для повтора используй команды выше и отдельную папку. Нужны неизменные входы и инструменты на время проверки. В доступных для скачивания пакетах этого режима пока нет.
