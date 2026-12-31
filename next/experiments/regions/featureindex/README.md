# One validation pass for a Qt rebuild

[Measured cost and results](RESULTS.md) · [По-русски](#по-русски) · [Замеры](RESULTS.md#по-русски) · [Input format and native tests](INPUTS.md) · [Previous per-command checks](../featureholdout/)

**A real change to `QT_FEATURE_datestring` took 4.13 s with the group index, 4.66 s with the previous cache and 9.54 s with GCC.** This includes 47 CMake compile edges, the archive and the linked consumer. GCC changed the build outputs. We reused 41 objects, then built the remaining six with GCC. This experiment runs in a dedicated test harness. It is not a feature of the downloadable compiler.

## Where the time went

* Before the edit, store the original header, per-command macro histories, dependencies, include searches and object bytes. Compare the recorded graph with an ordinary uninstrumented build. [Precompute](precompute.py) the eligible switches for each command from the original history alone. Store that table, the unique path spellings and the digest of the [native checker](inputs.cc) under a content-addressed key.
* At the next build, infer the changed switch from bytes. If no entry could benefit, use ordinary Ninja directly. This early-out cannot authorize a cache hit.
* Otherwise run one C++17 process for the whole graph. It checks **7,533 distinct spellings** in this fixture, covering positive and negative searches. The selected header is checked separately. Each accepted object is hashed once and kept in memory for the duration of the graph. An input mismatch or a failed preflight discards the group. Once restoration starts, any launcher error stops the run.
* Compare every object, depfile, archive, member order, executable, consumer output and graph with ordinary GCC after the edit. Check that the next Ninja call is a no-op. Separately verify that the two cache methods identify exactly the same source-to-object and depfile pairs, not just the same count.

## Reproduce the study

Use the [frozen Debian Qt fixture](../featureninja/#run), GNU 16.2, Qt 6.8.2, the matching tracer and lab6 launcher. Build `inputs` from [these instructions](INPUTS.md#build-and-test). Use an absolute path, a fresh private output directory and a writable **private copy** of the selected header. Keep all other inputs, tools and mounts frozen until the process finishes. The flag `--frozen` asserts that external condition.

~~~sh
lab=next/experiments/regions/featureindex
python3 -B -Werror -m unittest discover -s "$lab"
set -- touch QT_FEATURE_datestring QT_FEATURE_itemmodel
python3 -B -Werror "$lab/study.py" \
  /usr/lib/igcc/toolchains/16/bin/g++ /work/feature1/cxx \
  /work/regions-qt /work/index-run \
  --private /work/qthdr1/root --autogen /work/feature-auto1 \
  --launcher /work/dist/lab6-1/unpacked/usr/bin/igcc-lab-launch \
  --checker "$PWD/inputs" --frozen --jobs 12 --pairs 2 --edits "$@"
python3 -B -Werror "$lab/verify_index.py" /work/index-run/group.json \
  --jobs 12 --pairs 2 --edits "$@" --checker "$PWD/inputs"
~~~

Format 3 pins the group scripts, native source and checker executable before and after the run. It records the order, fingerprints each timed restoration set and checks these against the separate per-command replay. The study also validates the report before writing it. To recheck a legacy format-2 report, omit the verifier's `--checker` argument. Its original code is in commit `028d19b`.

For the secondary set, start a new run in a fresh directory and use these switches in order.

~~~sh
set -- QT_FEATURE_filesystemwatcher QT_FEATURE_cxx11_future QT_FEATURE_timezone \
       QT_FEATURE_itemmodel QT_FEATURE_transposeproxymodel
~~~

### Scope and measurement

The runner forces the same header rewrite before each side. It restores the source bytes in between, without doing a full unedited build between sides. Ninja must actually rebuild all 47 edges. Each case uses GCC → old cache → index and the reverse order. This balances GCC and the index. The old cache stays in the middle. Timers end at Ninja exit. They include cache startup, validation, misses, object restoration, packaging and linking. They exclude CMake setup, one-time preparation, post-run checks and launcher teardown. Neither cache writes a replacement generation during a measured edit.

This is a **read-only, single-header, trusted fixture**. No public launcher accepts arbitrary commands this way. Two changed switches, a different grammar, a changed tool or an unsupported input require fallback or stop the test. The group check can reject more cases than the original, including path aliases that resolve differently. The [assembler probes](../featureasm/) illustrate why a normal C++ depfile and a few byte patterns cannot prove complete input coverage for arbitrary projects. A shared mutable workspace or an untrusted cache falls outside this protocol.

## По-русски

При реальной правке `QT_FEATURE_datestring` одни и те же 47 заданий Ninja с архивом и линковкой заняли **9,54 с на GCC, 4,66 с с прежним кешем и 4,13 с с общим индексом**. Собрали шесть объектов, ещё 41 восстановили. Обычная сборка подтвердила изменение результата.

Раньше каждый файл заново проверял, читал ли он изменённый флаг. Теперь при наполнении кеша заранее запоминаем, какие переключатели точно можно пропустить. Набор будущих правок при этом неизвестен. Небольшая программа на C++ за один проход сверяет 7 533 уникальных пути. Если заранее видим, что придётся перекомпилировать всё, сразу запускаем обычную сборку.

Проверяем один замороженный проект с одной правкой заголовка за раз. При каждой смене порядка заново записываем заголовок и требуем реального запуска всех 47 заданий. Сверяем все выходные файлы, зависимости, порядок объектов в архиве и поведение тестовой программы. За пределами замеров проверяем, что оба способа выбрали одни и те же файлы с теми же данными. Холодный запуск оплачивает сбор сведений и создание индекса. Время создания кеша приводим отдельно. Установленный `ig++` пока работает без этого механизма.
