# A second visit to the same Qt feature header

[По-русски](#по-русски) · [Raw timing counters](results.json) · [Earlier selective index](../featuremix/) · [Decision code](repeated.py)

**29.62 s → 5.29 s** for a shared header change plus a function edit on two workers. The extra rule saved two more compilations. At twelve workers, one of the remaining files still determined the finish time. This is an opt-in experiment on a frozen Qt Creator module. It is separate from the Debian compiler package.

~~~text
QmlPuppetCommunication   -j2   datestring and tokenNumber
GCC 16.2                 ██████████████████████████  29.621 s
Single visit allowed     ██████                       6.767 s
Second visit allowed     █████                        5.288 s
~~~

### Which compilations can we skip?

The earlier index rejected every second visit to the selected configuration file. The new index also accepts **exactly two** visits to the same file with both complete sequences of definitions in order. For a candidate switch its entire recorded history must be the two definitions. A read, an undefined test, a redefinition elsewhere or a third visit disqualifies it. This evidence only applies to the fixed flags and one validated switch edit. The existing path, action, tool, generated file and payload checks still apply.

The original index stays immutable. Building a new one from its traces took 120 ms once, covering 90 additional command and switch pairs across 33 switches. Add this to the [recording and verification costs](../featuremix/#checks-and-costs) before estimating payback. A normal build with no saved traces cannot use the shortcut.

| Qt switch | Also edit C++ | Jobs | Changed objects | Hits before → after | GCC s | One visit s | Up to two s | Paired ratio |
|---|:---:|---:|---:|---:|---:|---:|---:|---:|
| datestring | yes | 2 | 3 | 40 → 42 | 29.621 | 6.767 | 5.288 | 5.60× |
| datestring | no | 2 | 2 | 41 → 43 | 29.607 | 6.104 | 4.689 | 6.31× |
| datestring | yes | 12 | 3 | 40 → 42 | 9.517 | 4.169 | 4.061 | 2.34× |
| filesystemwatcher | yes | 12 | 1 | 43 → 46 | 9.493 | 2.195 | 1.917 | 4.95× |
| permissions | yes | 12 | 1 | 40 → 40 | 9.503 | 4.348 | 4.354 | 2.19× |
| filesystemwatcher | no | 12 | 0 | 44 → 47 | 9.514 | 2.193 | 0.760 | 12.52× |

The last switch did not change a single output in this module. It measures the cost of proving a no-op and relinking. The permissions switch still had observable uses, so the extra rule bought nothing. In the mixed cases the linked test observes 36 instead of 29.

Each trial includes setup, Ninja, the static archive and the link. Two runs in opposite orders on a Ryzen 5 3600, Debian amd64, Qt 6.8.2, GCC 16.2, GNU C++20, `-O0 -g` and mold. No PCH, unity, ccache or live parser. The [results](results.json) record elapsed, setup, lookup in nanoseconds and hits. Each time includes its nested intervals. The table uses medians of elapsed times and paired ratios. After timing we check the 47 object and dependency pairs, every archive member, executable, program result, Ninja graph and no-op rebuild. A separate per-command implementation checks every hit.

### Reproduce

First run the [previous experiment](../featuremix/#reproduce-on-the-frozen-debian-fixture) in the same isolated Debian tree. Preserve its original `out` and a trusted `pin` containing the SHA-256 of the verified `mix.json`. Keep the source snapshot, tools, mounts and generated inputs frozen externally. Use a new output filename for every report.

~~~sh
r=next/experiments/regions
python3 -B -Werror -m unittest discover -s "$r/featurevisits"
python3 -B -Werror "$r/featurevisits/visit_times.py"
cxx=/usr/lib/igcc/toolchains/16/bin/g++
trace=/work/feature1/cxx
python3 -B "$r/featurevisits/witness.py" "$cxx" "$trace" /work/visit-witness --jobs 8
set -- datestring-token filesystemwatcher-token permissions-token filesystemwatcher
python3 -B "$r/featurevisits/trial_visits.py" "$cxx" "$trace" /work/regions-qt "$out" \
  --private /work/qthdr1/root --autogen /work/feature-auto1 \
  --launcher /work/dist/lab6-1/unpacked/usr/bin/igcc-lab-launch \
  --checker /work/helpers/inputs --group-checker /work/helpers/groups \
  --frozen --jobs 12 --pairs 2 --edits "$@" --seed "$pin" --output "$out/visits.json"
python3 -B "$r/featurevisits/verify_visits.py" "$out/visits.json" "$out/mix.json" \
  /work/helpers/inputs /work/helpers/groups --jobs 12 --pairs 2 --edits "$@" --seed "$pin"
~~~

For two workers use `set -- datestring-token datestring` and `--jobs 2` on a two-worker seed. The separate witness compiled 48 small cases with the traced compiler and its ordinary control, before and after the edit. It allowed 14 restores. The 21 changed outcomes had zero hits. The `-g3` counterexample changes debug information even for an unused switch. Keeping the exact flag guard is essential.

## По-русски

Раньше при повторном чтении общего заголовка мы перестраховывались и запускали компилятор. Теперь допускаем ровно два полных прохода по одному и тому же файлу в исходном порядке. В истории изменённого макроса должны остаться только эти два определения. Если код хотя бы раз проверил значение, объект придётся собрать заново. Сохраняются проверки команд, остальных файлов и содержимого кеша.

При изменении `QT_FEATURE_datestring` и тела `TokenCommand::tokenNumber` на двух потоках удалось вернуть из кеша 42 объекта из 47 вместо 40. Получилось 5,29 с против 29,62 с у обычной пересборки. На двенадцати потоках те же правки заняли 4,06 с против 9,52 с. Для `permissions` новый допуск не дал дополнительных попаданий. В последней строке таблицы вообще не поменялся ни один объект. Время 0,76 с показывает стоимость проверки, восстановления и линковки при таком удачном сценарии.

Это исследование на зафиксированном модуле Qt Creator с заранее записанными данными. Время первого наполнения и проверки кеша указано отдельно. Каждый замер повторён в обратном порядке. После него проверяем все объекты, зависимости и итоговую программу. На 48 отдельных примерах C++ выявили в том числе важное ограничение. При `-g3` в отладочной информации меняется даже неиспользуемый макрос. Поэтому такой режим здесь исключён. В обычном пакете эксперимент выключен.
