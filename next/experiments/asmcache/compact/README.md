# One full recording and two exact deltas

[pack.py](pack.py) stores the [asmcache](../) recording for A, the changes
from A to B, and the changes from B to C. It reads completed snapshots
and never supplies compiler input to a project. [По-русски](#по-русски)

The writer checks the ordinary compiler controls through
[verify_cache.py](../verify_cache.py). It then builds a new private store,
reopens it and compares all **15 files** with the original files byte for
byte. Each generation includes assembly, compiler state, source ranges,
the original manifest and its completion marker. A subsequent process
can check all restored lengths, digests and joins without the original
store. The writer still requires complete recordings for all three versions.
This tests storage and preserves the cost of recording the original inputs.

### Measured on GCC 16.2, Linux x86-64

The [writer](results/pack.json) restored all 15 files exactly. A
[separate reader](results/reopen.json) reconstructed the same three
generations using the compact store and the [original reports](../results/chain.json).
The reader checked digests without comparing against the large files again.

| Generation | Original files, bytes | Compact files, bytes | Changed headers after shifting offsets | New GIMPLE payloads |
| --- | ---: | ---: | ---: | ---: |
| A, full recording | 135,218,651 | 15,561,406 | — | — |
| B, loop condition | 135,218,694 | 9,524 | 1 | 1 |
| C, return value | 135,218,694 | 5,227 | 0 | 1 |
| **Total** | **405,656,039** | **15,576,157** | **1** | **2** |

The two edits added **14,751 bytes** to the compressed base. All files
together used 96.16% fewer bytes. Occupied blocks went from 405,700,608 to
15,618,048 bytes. To isolate the effect of reuse, compressing the three
sets of payloads separately took 46,679,666 bytes. Storing the base and
two deltas took 15,570,547 payload bytes, a further 66.64% reduction at the
same compression level.

Encoding, checking the deltas and syncing the files took 6.439 s in total.
The second process spent 5.391 s restoring and checking A, B and C in order.
These sums exclude initial compiler runs and the writer's preliminary
verification. This one run measures disk usage and processing costs only.

### What the delta contains

* Unchanged assembly comes from the parent. Changed intervals include the
  full recorded frame, including any directives around the function body.
  Reconstruction must agree with the entire child assembly.
* A cumulative displacement updates both assembly positions in each
  56-byte frame header. Every other difference from the full recording
  is stored explicitly. An entry may contain a replacement header, a new
  GIMPLE payload or both, even outside the edited functions.
* Source range events are stored in full. Each generation carries the previous
  compact manifest hash and the original parent identity. Truncation, a
  stale parent, a damaged payload or an incomplete generation causes refusal.
  Readers bound the decompressed size and reject trailing compressed data.
* All three streams use zlib level 1. The comparison also compresses each
  original stream independently at the same level. Metadata can outweigh
  the savings on small inputs.

### Reproduce

Use the original archive and the three separate [runner](../run_cache.py)
reports. Use a new destination outside the original store. The second
command needs only the archive, reports and compact store. Both commands
emit JSON on standard output.

```bash
e=next/experiments/asmcache/compact
python3 -B "$e/pack.py" /work/ide.tar.gz /work/compact1 log/asmcache1-{A,B,C}.json --from-store /work/asmcache1
python3 -B "$e/pack.py" /work/ide.tar.gz /work/compact1 log/asmcache1-{A,B,C}.json
```

`total.original_bytes` and `total.compact_files` count all regular files
by length. `source_allocated` and `compact_allocated` use occupied blocks
reported by the filesystem. The payload-only comparison uses
`independent_payload_z` and `compact_payload_z`. Timings cover reading,
compression, writing with synchronization, and reconstruction with checks in
separate intervals. The second read can benefit from a warm filesystem cache.

### Audit without the large snapshots

Run `python3 -B "$e/test_pack.py"` and `python3 -B "$e/test_audit_compact.py"`.
[The audit](audit_compact.py) binds both JSON reports to the three reviewed
source versions and the original controls. It verifies the totals, lengths,
frame counts, seals and agreement of two reads. It cannot repeat byte comparisons
without the actual files. Explicit report paths allow testing before publication.

```bash
python3 -B "$e/audit_compact.py"
python3 -B "$e/audit_compact.py" pack.json reopen.json --chain chain.json
```

For independent SHA-256 checks add `--expect`, `--expect-reopen` and
`--expect-chain` with the corresponding digest. With no arguments, the
auditor requires `results/pack.json`, `results/reopen.json`, and
`../results/chain.json` relative to this directory. Each JSON file must
have a sibling `.sha256` containing the lowercase digest alone.

## По-русски

[Прототип](pack.py) хранит полную запись A, изменения B относительно A
и изменения C относительно B. Он работает в отдельном частном каталоге.
Сначала проверяет полные снимки и результаты независимой сборки через
[verify_cache.py](../verify_cache.py). Затем заново открывает компактное
хранилище и побайтово сверяет с оригиналами **15 файлов**. На каждое поколение
приходятся ассемблер, состояние GCC, карта строк, манифест и отметка о завершении.

### Результат на GCC 16.2 под Linux x86-64

[При записи](results/pack.json) все 15 файлов совпали побайтно.
[Второй процесс](results/reopen.json) восстановил те же три поколения и
проверил хеши по [исходным отчётам](../results/chain.json) без повторного
сравнения с большими файлами.

| Поколение | Исходные файлы, байт | Компактные файлы, байт | Замены заголовков после сдвига позиций | Замены GIMPLE |
| --- | ---: | ---: | ---: | ---: |
| A, полная запись | 135 218 651 | 15 561 406 | — | — |
| B, условие цикла | 135 218 694 | 9 524 | 1 | 1 |
| C, возвращаемое значение | 135 218 694 | 5 227 | 0 | 1 |
| **Всего** | **405 656 039** | **15 576 157** | **1** | **2** |

Две правки добавили к сжатой базе **14 751 байт**. Суммарная длина файлов
сократилась на 96,16%. Занятое место по блокам файловой системы уменьшилось
с 405 700 608 до 15 618 048 байт. Чтобы отделить вклад повторного использования
от обычного сжатия, сравнили потоки без служебных файлов. При одинаковом
уровне zlib независимое сжатие трёх записей дало 46 679 666 байт, а база
и две дельты заняли 15 570 547 байт. Это ещё 66,64% экономии.

Кодирование, проверка дельт и синхронизация файлов заняли суммарно 6,439 с.
Второй процесс потратил 5,391 с на последовательное восстановление и проверку
A, B и C. Исходные запуски GCC и предварительная проверка перед упаковкой
в эти суммы не входят. По одному замеру места и времени обработки судить
об ускорении сборки нельзя.

### Как проверить

В дельту ассемблера попадают изменённые интервалы целиком с окружающими
директивами. В заголовках функций восстанавливаются обе позиции по накопленному
сдвигу. Любое дополнительное расхождение сохраняется явно, включая изменения
свойств стека и GIMPLE у функций вне правки. Карта строк записывается полностью.
У каждого поколения проверяются хеши обоих родительских манифестов, длины
и содержимое потоков. Оборванная запись, повреждение или подмена родителя
останавливают проверку.

[Первая команда](#reproduce) требует полную цепочку и новый путь вне
исходного каталога. Вторая заново открывает компактные данные без доступа
к большим снимкам. Нужны архив и три исходных отчёта. Обе команды выводят
JSON. Скрипт ничего не устанавливает в проект. Для создания дельт нужны
полные исходные записи, поэтому время на их получение остаётся в цене опыта.

Сравнивай общие длины файлов `original_bytes` и `compact_files` отдельно
от занятых блоков `source_allocated` и `compact_allocated`. Вклад дельт виден
при сравнении `independent_payload_z` и `compact_payload_z`. Это размеры
потоков без манифестов, сжатых zlib на уровне 1. На маленьких входах
служебные данные могут перевесить выигрыш. Повторное чтение может идти
из файлового кеша ОС.

[Автономный аудит](audit_compact.py) проверяет связь отчётов с исходной
цепочкой, размеры, число записей, хеши и согласованность двух запусков.
Для повторного сравнения байтов нужны сами файлы. Используй [команду
с явными путями](#audit-without-the-large-snapshots) или запусти аудит без
аргументов при наличии трёх указанных JSON и соответствующих файлов `.sha256`.
