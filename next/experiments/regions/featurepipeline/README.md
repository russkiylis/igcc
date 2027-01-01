# Overlap tool checks with the cache lookup

**Preparing the rebuild took 135–151 ms instead of 312–327 ms on twelve workers.** This reduces latency before Ninja starts. It does not change which objects are eligible. [По-русски](#по-русски) · [Timings](results.json) · [Against ccache](../featurecompare/)

The [earlier experiment](../featurevisits/) opened the tools, reconstructed the commands and checked 7,533 input paths in sequence. Here a small [C++ reader](images.cc) verifies the tool files while the parent reconstructs the build plan. With four or more workers a third task checks the index, dependencies and payloads. With two, the parent handles both the plan and lookup in order. All required checks must succeed before handing any results to Ninja.

The fixture is a frozen copy of the 47-object QmlPuppetCommunication library from Qt Creator 16.0.1. The flags, commands and feature switches are pinned. This requires a trusted tree with external protection against concurrent edits, replaced tools and changes to the include search. The program makes no such guarantee on its own. The timer starts after one-time enrollment, includes checks, building, archiving and linking, and stops when Ninja returns. Independent output comparison, the no-op check and verifying the predicted hits are outside the measured interval.

| Jobs | Edit | Changed objects | Hits | GCC s | Serial s | Overlap s | Serial setup ms | Overlap setup ms | vs serial |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | datestring-token | 3 | 42 | 29.631 | 5.307 | 5.170 | 317.7 | 193.0 | 1.027× |
| 12 | filesystemwatcher-token | 1 | 46 | 9.567 | 1.942 | 1.749 | 327.2 | 145.6 | 1.110× |
| 12 | datestring-token | 3 | 42 | 9.567 | 4.067 | 3.856 | 311.6 | 135.1 | 1.055× |
| 12 | filesystemwatcher | 0 | 47 | 9.495 | 0.790 | 0.598 | 325.6 | 151.0 | 1.321× |

The `-token` cases also change `TokenCommand::tokenNumber`. The last row is a zero-change control. Two rounds use opposite orderings. Ratios are medians of the paired ratios. Replaying this experiment on one host does not predict the speedup of an entire Qt application.

Each `gcc`, `serial` or `overlap` row in the JSON holds total, preparation, lookup and hit count. The `detail` fields are image checks, build plan, lookup and elapsed time until all three finish. All times are in nanoseconds. Nested intervals overlap and must not be summed. The comparison includes both parallel scheduling and the new tool reader, so it does not isolate either change.

### Reproduce

Start with a verified [featuremix seed](../featuremix/#reproduce-on-the-frozen-debian-fixture). Save the original SHA-256 of `mix.json` as `pin` when it is created. Keep the source tree, build configuration, mounts, negative paths and tools frozen for the run. Use an isolated build directory and a new output path for each series. The 12-job and two-job source snapshots and indexes are separate. The [comparison with ccache](../featurecompare/) needs a different launcher from the start.

~~~sh
r=next/experiments/regions
python3 -B -Werror -m unittest discover -s "$r/featurepipeline"
PYTHONPATH="$r/featurepipeline" python3 -B -c \
  'import check_tools, pathlib; check_tools.build(pathlib.Path("/work/helpers/images"))'
cxx=/usr/lib/igcc/toolchains/16/bin/g++
trace=/work/feature1/cxx
launcher=/work/dist/lab6-1/unpacked/usr/bin/igcc-lab-launch
set -- filesystemwatcher-token datestring-token filesystemwatcher
python3 -B "$r/featurepipeline/pipeline.py" "$cxx" "$trace" /work/regions-qt "$out" \
  --private /work/qthdr1/root --autogen /work/feature-auto1 --launcher "$launcher" \
  --checker /work/helpers/inputs --group-checker /work/helpers/groups \
  --images /work/helpers/images --output "$out/pipeline.json" \
  --frozen --jobs 12 --pairs 2 --edits "$@" --seed "$pin"
python3 -B "$r/featurepipeline/verify_pipeline.py" "$out/pipeline.json" "$out/mix.json" \
  /work/helpers/inputs /work/helpers/groups /work/helpers/images \
  --jobs 12 --pairs 2 --edits "$@" --seed "$pin"
~~~

For two jobs set `set -- datestring-token` and use `--jobs 2` in both commands on that seed. [The public checker](../featurecompare/measurements.py) recalculates timing ratios only. The original checker needs the private build and its inputs.

## По-русски

**Подготовка перед запуском Ninja стала примерно вдвое быстрее при 12 задачах.** Пока одна часть проверяет файлы компилятора, другая сверяет команды сборки, а третья проверяет индекс, входные файлы и готовые объекты. При двух задачах проверка команд и индекса идёт последовательно. Запуск разрешён только после завершения всех проверок.

В таблице `Serial` означает прежний последовательный вариант проверки, `Overlap` — новый вариант. Оба запускают саму сборку на одинаковом числе потоков и находят одни и те же объекты. Для `datestring-token` при 12 задачах вся пересборка с линковкой заняла 3,86 с вместо 4,07 с. Отдельная строка `filesystemwatcher` показывает изменение заголовка без изменения объектов.

Этот механизм пока применим только к проверенной копии проекта. Папка и окружение должны оставаться неизменными во время сборки. Время создания снимка здесь не учтено. Его стоимость и прямое сравнение с ccache приведены в [отдельном отчёте](../featurecompare/#по-русски).
