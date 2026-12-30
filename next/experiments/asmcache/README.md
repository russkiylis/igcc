# A disk snapshot across two successive C++ edits

Can a fresh GCC process safely use the previous edit as its starting point?
This experiment checks one specific sequence in Qt Creator 16.0.1.
[По-русски](#по-русски)

Follow-up tests cover [the gaps between skipped functions](sections/), [how GCC allocates constant labels](varasm/) and [when changing an ELF symbol reference produces the wrong object](matrix/).

| Generation | `src/plugins/lua/bindings/settings.cpp` | Prior snapshot |
|---|---|---|
| A | Original file | None |
| B | Change `<=` to `<` in the loop on line 403 | A |
| C | Keep the loop edit and change `TriState::Default` to `TriState::Enabled` on line 512 | B |

The [earlier two-edit run](../checkpoint/results/full.json.gz) last replaced
function 776 and first skipped function 902. Its [join](../checkpoint/ranges.py)
discarded the freshly compiled range covering functions 777–901. The new
[plugin generator](boundary.py) records both assembly positions at the first
skipped `expand` gate. The runner compares all bytes before, between and
after the replacements up to that point, including directives. It checks each
replacement's symbol and surrounding bytes. Only then can it append the saved
suffix. A deliberate `.error` guards the partial stream.

### What the Core i3 actually did

Each subsequent process reused the previous disk state across a new edit. In [both trials](results/chain.json), the backend skipped 29,805 of 30,706 functions. The compiler still had to read the C++ input and inspect the functions. **The experiment as a whole is slower than an ordinary build.** A fresh full recording still follows each partial compilation.

| Time in seconds, one run | Ordinary `-c` | Scan and replay | Refresh | All validation, including ordinary `-c` | Total experiment |
|---|---:|---:|---:|---:|---:|
| A · initial | 56.54 | 2.00 (scan only) | 63.18 | 107.72 | 172.91 |
| B · loop | 57.47 | 42.61 | 63.56 | 109.00 | 215.18 |
| C · selection | 56.77 | 43.80 | 63.01 | 108.50 | 215.31 |

* [Compact storage](compact/) restored all 15 files exactly. Keeping the first snapshot and two compressed deltas took **15.58 MB** compared with 405.66 MB uncompressed. The compressed base already takes 15.56 MB. The two changes cost 9,524 and 5,227 bytes on top. This is a space result for one sequence.
* [Projecting the new state](refresh.py) exactly reconstructed both full recordings in memory using fragments from those same full recordings. The [byte counts](results/refresh.json) show what might be reused. The prototype cannot yet get all these fragments from a partial run.
* [Using A directly for C](anchored.py) avoided recording B. The complete joined assembly and object matched a fresh C. A stricter [tail comparison](results/anchored.json) **refused** the result. The output between skipped functions first differed after function 1,229. Its total differed by 13,024 bytes. We retain the refusal even though this particular output passed the independent controls.
* [A narrower ELF trial](objects/) checks whether just one reference changes for the selection edit. Neither this experiment nor the disk snapshots are enabled in igcc.

### What a successful run establishes

* [run_cache.py](run_cache.py) uses ordinary `-c` and `-S` controls without
  the plugin for **each** generation. The replay and the new full recording
  must agree with them on status, diagnostics, dependencies, object and
  complete assembly. Diagnostics must be empty. Each frame's boundaries in
  the new recording must match the replay after adjusting for replacements.
  A refusal or rollback ends the experiment.
* [snapshot.py](snapshot.py) writes `state.bin`, `assembly.bin`, `events.bin`,
  `manifest.json` and `complete` to a private staging directory. It flushes
  and syncs the files before renaming the directory. A new process checks
  sizes, SHA-256, source, parent, command, environment, scripts, tools and
  headers independently discovered with `-M`. The runner checks headers again
  after compilation. It refuses stale, incomplete or already existing output.
  Checksums assume a trusted local account.
* [verify_cache.py](verify_cache.py) uses the three snapshots and original
  archive to rebuild both joins independently from the recorded boundaries.
  **Run it before removing the snapshots.** [audit.py](audit.py) can later
  check the three JSON reports alone against the pinned sources, function
  identities and changed bodies in the earlier experiment. It also checks
  control signatures, the parent chain, offsets, skipped counts, the shared
  boundary in B, timings and the report digest. It cannot recover the
  assembly bytes or recompute a deleted snapshot's seal.
* This is a private experiment on an extracted archive. It has no installation
  or build integration and never supplies a project with an object. Source
  ranges are scheduling hints. Matching GIMPLE dumps alone cannot establish
  correctness for arbitrary edits. A full recording still runs after every
  change, so a replay time alone does not measure build acceleration.

### Run on the checkpoint machine

Linux amd64, GCC 16.2.0 at `/usr/lib/igcc/toolchains/16/bin/g++` with matching
plugin headers, GNU assembler, Qt 6 and system headers from the `ide-gcc`
plan, Bash, GNU coreutils and Python 3.11+. The pinned command uses `-O0`
without debug info, PCH or linking. Copy the [files below](#files) with their
repository paths. Set `QT_CREATOR_TAR` to the archive. Pick fresh, private
paths on local storage. The previous experiment used about 135 MB per
generation for assembly and state alone. Allow room for three generations,
the extracted sources and intermediate files.

From the repository root, run each generation in its own process. Keep the
same absolute cache path and environment. If an attempt fails, use a new
directory. The runner will not clear an abandoned `work` directory.

```bash
e=next/experiments/asmcache
python3 -B "$e/test_asmcache.py"
for k in A B C
do
    python3 -B "$e/run_cache.py" "$QT_CREATOR_TAR" /work/asmcache1 "/work/asmcache1-$k.json" --step "$k" || exit 1
done
python3 -B "$e/verify_cache.py" "$QT_CREATOR_TAR" /work/asmcache1 /work/asmcache1-{A,B,C}.json
```

To prepare the small report **after** this check, combine the JSON objects
in A, B, C order. Run the standalone audit on the machine holding the
[checkpoint reference](../checkpoint/results/full.json.gz). For example, with
all three reports under `/work`, use the following commands.

```bash
python3 -B - /work/asmcache1-{A,B,C}.json <<'PY'
import json, pathlib, sys
docs = [json.loads(pathlib.Path(p).read_bytes()) for p in sys.argv[1:]]
with pathlib.Path("/work/chain.json").open("x") as output:
    print(json.dumps(docs, sort_keys=True, separators=(",", ":")), file=output)
PY
python3 -B "$e/test_audit.py"
python3 -B "$e/audit.py" /work/chain.json
```

The explicit path checks an unpublished report. Add `--expect "$SHA256"` for
an independently retained digest of those exact bytes. With no arguments
`python3 -B "$e/audit.py"` requires `results/chain.json` next to
`results/chain.sha256` inside this experiment. The latter contains only the
64 lowercase hexadecimal digits and an optional newline. The single-process
`run_cache.py` mode without `--step` is a separate smoke test. Its one report
works with `verify_cache.py` and is excluded from this three-process audit.

Use the following checks on the saved results without compiling anything. The second command also verifies the negative result.

~~~sh
python3 -B "$e/audit.py"
python3 -B "$e/verify_steps.py"
python3 -B "$e/compact/audit_compact.py"
~~~

### Files

* `next/experiments/asmcache/`
* `next/experiments/checkpoint/{checkpoint.inc,compose.py,ranges.py}`
* `next/experiments/functions/{build,delta.cc,compare.py,rebuild.py}`
* `next/experiments/siblings/{bench.py,creator.py}`
* `next/experiments/resume/{build_test.py,cases.py,driver.py,launch.py}`
* `next/review/prefixes.py`, `bench/github/{check.py,quick.py}`, `bench/edit/fixture.py`
* `releases/0.4.0/github/plans/ide-gcc/compile_commands.json.xz`
* `qt-creator-v16.0.1.tar.gz`, SHA-256
  `c359c91f2b4b641b1fb0271384f74734c8ef8438c38f4823ef5fbaa6a18aa9e3`
* For `audit.py` and `test_audit.py`, also `next/experiments/checkpoint/results/full.json.gz`.
  Neither needs the Qt archive, the compilation database, GCC or the snapshots.

### Reading the times

`scan_ns` covers source setup and header discovery and hashing. `replay_ns`
includes loading snapshots, partial compilation, checking the join and
assembling the candidate in B and C. `validation_ns` includes the ordinary
`-c` time (`direct_ns`), the independent `-S` and comparisons. `refresh_ns`
includes a full new recording, rechecking inputs and writing the snapshot.
`total_ns` sums those four stages. Archive extraction, plugin construction
and the separate verification commands are outside that total.

## По-русски

В следующих опытах проверяем [промежутки между пропущенными функциями](sections/), [нумерацию констант GCC](varasm/) и [ошибки при замене ссылки на символ ELF](matrix/).

Проверяем, сможет ли новый процесс GCC использовать сохранённый результат
предыдущей правки. Берём `src/plugins/lua/bindings/settings.cpp` из Qt Creator
16.0.1. A — исходный файл. В B меняем `<=` на `<` в цикле на строке 403.
В C сохраняем эту правку и на строке 512 заменяем `TriState::Default` на
`TriState::Enabled`. Для C читаем с диска проверенную B.

### Что получилось на Core i3

В [обоих переходах](results/chain.json) новый процесс смог прочитать состояние предыдущей версии с диска. Для 29 805 из 30 706 функций пропустили генерацию машинного кода. Компилятору по-прежнему пришлось разобрать исходник и проверить функции. **Опыт целиком пока медленнее обычной сборки.** После частичной компиляции мы ещё раз полностью записываем новое состояние.

| Время в секундах, по одному запуску | Обычная `-c` | Проверка входов и повторное использование | Обновление | Все сверки, включая обычную `-c` | Весь опыт |
|---|---:|---:|---:|---:|---:|
| A · начало | 56,54 | 2,00 (только входы) | 63,18 | 107,72 | 172,91 |
| B · цикл | 57,47 | 42,61 | 63,56 | 109,00 | 215,18 |
| C · выбор | 56,77 | 43,80 | 63,01 | 108,50 | 215,31 |

* [Компактное хранение](compact/#по-русски) восстановило все 15 файлов побайтно. Базовый снимок и две сжатые разницы заняли **15,58 МБ** вместо 405,66 МБ без сжатия. Сама сжатая база занимает 15,56 МБ. Две правки добавили к ней 9 524 и 5 227 байтов. Эти числа описывают расход места на конкретной последовательности.
* [Модель обновления](refresh.py) точно восстановила оба состояния в памяти. Пока для этого взяли фрагменты из тех же полных записей. [Подсчёт байтов](results/refresh.json) показывает, что можно переиспользовать. Получать все нужные фрагменты при частичной компиляции ещё предстоит.
* При [переходе сразу из A в C](anchored.py) не понадобилась запись B. Итоговый ассемблер и объект совпали с обычной сборкой. Но [дополнительная проверка](results/anchored.json) **отклонила результат**. Между пропущенными функциями первое различие возникло после функции 1 229. Общая разница составила 13 024 байта. Сохраняем отказ, несмотря на совпадение результата в этом конкретном случае.
* [Опыт с ELF](objects/#по-русски) проверяет, можно ли при второй правке обойтись заменой одной ссылки. В обычном igcc оба опыта выключены.

В [предыдущем опыте](../checkpoint/results/full.json.gz) последняя замена
была в функции 776, первый пропуск — в 902. [Прежняя склейка](../checkpoint/ranges.py)
отбрасывала уже сгенерированный код функций 777–901. Новый
[плагин](boundary.py) фиксирует обе позиции в ассемблере при первом пропуске
`expand`. Сверяем все байты до правок, между ними и до этой границы,
проверяем имена функций и окружающие директивы. Только потом присоединяем
старый хвост. Защитная директива `.error` препятствует случайной сборке
неполного потока.

[Запуск](run_cache.py) для каждого поколения отдельно выполняет обычные
`-c` и `-S` без плагина. Требуются успешное завершение, пустая диагностика
и побайтовое совпадение зависимостей, объекта и всего ассемблера с контрольной
сборкой. В B и C сначала проверяем результат пропуска функций, затем делаем
новую полную запись. Границы каждой функции должны совпасть с учётом сдвига.
Отказ плагина или откат останавливает опыт.

[Снимок](snapshot.py) содержит состояние, ассемблер, события, манифест и
отметку о завершении. После `fsync` файлов временный каталог переименовывается
целиком. Следующий процесс проверяет размеры, SHA-256, исходник, родительскую
запись, команду, окружение, скрипты, инструменты и содержимое заголовков.
Для заголовков дважды выполняется `-M`, до компиляции и после неё. Повреждённые
и устаревшие записи отвергаются. Нужен частный каталог доверенного пользователя.

### Как запустить и проверить

На стенде `checkpoint` нужны Linux amd64, GCC 16.2.0 с заголовками плагинов,
GNU assembler, Qt 6 и окружение плана `ide-gcc`, Bash, GNU coreutils и
Python 3.11+. [Файлы](#files) перенеси с сохранением структуры каталогов.
Укажи путь к архиву в `QT_CREATOR_TAR` и выполни [команды из корня репозитория](#run-on-the-checkpoint-machine).
В старом опыте одна запись занимала около 135 МБ. Предусмотри место для трёх
поколений, исходников и временных файлов. Между процессами сохраняй путь и
окружение. После прерванного опыта укажи новый каталог.

**До удаления снимков** [verify_cache.py](verify_cache.py) восстанавливает
обе склейки по полным записям. Затем собери массив из трёх JSON в порядке
A, B, C по командам выше. [Автономная проверка](audit.py) сверяет версии
исходника, функции и изменённые тела с закреплённым предыдущим опытом,
сравнивает контрольные суммы внутри каждого запуска, проверяет связь поколений,
общую границу в B, сдвиги, число пропусков и суммы времени. По одному отчёту
нельзя повторить сравнение байтов и пересчитать хеш удалённого манифеста.

Для нового отчёта используй `python3 -B "$e/audit.py" /work/chain.json`.
Параметр `--expect "$SHA256"` сверяет независимо сохранённый хеш. Без аргументов
нужны `results/chain.json` и соседний `results/chain.sha256` с 64 строчными
шестнадцатеричными цифрами. Режим без `--step` выполняет всё в одном процессе.
Его единственный отчёт подходит для `verify_cache.py`. Автономная проверка
принимает только три раздельных отчёта.

В `total_ns` входят подготовка исходника и проверка заголовков (`scan_ns`),
чтение снимка и частичная сборка (`replay_ns`), контрольные сборки
(`validation_ns`, внутри него обычная `-c` занимает `direct_ns`) и новая
полная запись с проверкой (`refresh_ns`). Распаковка архива, сборка плагина и
отдельная проверка отчётов учитываются за пределами этого времени.

Опыт работает на временной копии исходников без PCH и линковки. Он не
устанавливается в рабочий проект и не отдаёт ему объектные файлы. Карта
строк помогает выбрать момент пропуска. Совпадение GIMPLE не гарантирует
корректность для произвольной правки. Пока каждое поколение записывается
полностью, по одному `replay_ns` нельзя судить об ускорении сборки.
