# Preserving constant labels and assembler sections during partial code generation

[По-русски](#по-русски) · [Recording GCC decisions](README.md) · [Earlier interval failures](../sections/)

**The last policy reproduced every checked byte of the two-edit case.** A single Qt Creator `settings.cpp` translation unit produced 30,706 backend ranges on x86-64 GNU 16.2 at `-O0`. We ran the first 901, regenerated another 3,548, and skipped 26,257. The C++ frontend and GIMPLE still run on the file. The partial pass skips RTL expansion and subsequent backend work for eligible functions. The final assembly takes the whole suffix from A, including the 3,548 bodies recalculated as controls. GNU as assembles the entire object again. The checks cover all 29,805 intervals from the first skip through the file tail, as well as the retained bodies. The independently compiled assembly, object, depfile and diagnostics matched.

### What failed first

Each row describes a separate run from the original A to the same C. The changed functions occur before the first skip. Every row passed the **final** comparison because joining copied the original suffix. Comparing the discarded bytes exposed errors hidden by this copy. All rows with even one disagreement were rejected.

| Policy | Retained after cut | Skipped | Predicted text handoffs | Differing intervals | Differing retained bodies |
|---|---:|---:|---:|---:|---:|
| `rtl` | 4 | 29,801 | 0 | 3 | 1 |
| `constants-eh` | 3,548 | 26,257 | 0 | 0 | 250 |
| `section` | 3,548 | 26,257 | 141 | 0 | 109 |
| `entry` | 3,548 | 26,257 | 251 | 0 | 1 |
| `previous` with tracing | 3,548 | 26,257 | 250 | 0 | 0 |
| `previous` without tracing | 3,548 | 26,257 | 250 | 0 | 0 |

1. Retaining users of the RTL pool restored both RTL allocations, including one with no emitted label. Only 266 out of the original 965 tree reservations remained.
2. Retaining functions associated with constants and exception labels restored all 965 tree reservations and the allocation-kind sequence. But resetting `in_section` after skipped functions led GCC to emit an extra `.text` before 246 type directives and four alignments.
3. Predicting inherited text at the end of a skipped range helped when the next range followed immediately. Moving the decision to entry of a retained function also handles intervening output. It overpredicted one case where a section directive replaced an expected alignment.
4. The final policy requires the most recent recognized section switch in A to have been a bare `.text`. It never infers that state after a stack operation. The code changes GCC's internal section state only during partial replay. The resulting partial stream remains deliberately invalid on its own. Every interval and body must still match exactly. No directive is normalized away during comparison.

### Timing boundaries

In the traced trial, replay through assembly of the object took 18.229 s versus 21.100 s for direct GCC. With tracing disabled on C (A still traced), those times were 17.951 and 21.090 s. Each is one observation. The timer in [selective.py](selective.py) includes dependency rechecking, reloading the snapshot, the partial compilation, join and assembler. It excludes capturing A, the extra trace of A, selection, plugin construction, the final interval audit and the independent controls. **This is a component time, not end-to-end rebuild latency.**

### One reader prepared before either edit

[The second experiment](warm.py) creates **one** plugin from A. Its preparation function receives no edited source, line map of future changes or suffix cutoff. Only after the edit does it find the last affected function and filter the fixed retention set. Both tested changes happened to require the same prefix. The [saved numeric report](warm-amd64.json) is an extract of the local run without its private receipts or file paths.

| From the sealed A | Preflight | Replay through assembler | Interval and input checks | Total | Ordinary GCC |
|---|---:|---:|---:|---:|---:|
| B, loop edit | 0.451 s | 17.576 s | 0.365 s | 18.392 s | 21.078 s |
| C, loop and value edits | 0.454 s | 17.571 s | 0.361 s | 18.386 s | 21.130 s |

Combined warm time fell **42.208 → 36.778 s (12.9%)**. There was one run of each edit. The ordinary control came second for B and first for C. Each case used A independently, so this does not demonstrate chaining B into C. Both cases passed the same interval, function and output checks. The second experiment includes the local audit, hash checks, header scans and snapshot reload on the clock. The independent GCC controls (`-c` and `-S`), comparison against them and a final anchor check are outside that timer. The reference time is GCC `-c` only.

The one-time trace of A, loading checks and plugin generation added **23.362 s** on top of an already sealed snapshot. Including that preparation, the two trials cost **60.141 s**. Those two edits alone do not pay for setup. Even if savings stayed constant, this extra setup alone would take about nine similar uses to recover. Original capture and any newly required snapshot would cost more. This prototype checks two pinned changes and has no general proof of reuse for all C++.

### Reproduce

Use the [existing sealed A](../README.md), its original working path and the [matching trace compiler](README.md). All paths must be trusted and private. A new output directory is required for each invocation. Run one test at a time.

~~~sh
d=next/experiments/asmcache/varasm
python3 -B -Werror -m unittest discover -s "$d"
python3 -B -Werror "$d/selective.py" /work/ide.tar.gz /work/asmcache1 \
  /work/varasm1/cxx /work/replay-observed --policy previous --observe
python3 -B -Werror "$d/selective.py" /work/ide.tar.gz /work/asmcache1 \
  /work/varasm1/cxx /work/replay-control --policy previous
python3 -B -Werror "$d/warm.py" /work/ide.tar.gz /work/asmcache1 \
  /work/varasm1/cxx /work/replay-two-edits
~~~

A completed rejection writes `result.json` and exits 2. Setup or replay errors are separate failures. A passing case is evidence for this frozen input only. No heuristic proves that an arbitrary skipped C++ function is unchanged.

## По-русски

**Первый вариант с нулём расхождений на двух правках `settings.cpp`.** Из 30 706 диапазонов кода GCC сгенерировал первые 901 и ещё 3 548 функций, для остальных 26 257 пропустили генерацию. Сверили все промежутки и каждое тело, которое компилятор всё же выдал после первой пропущенной функции. Обычная сборка подтвердила байтовое совпадение ассемблерного и объектного файлов, зависимостей и диагностики.

У ранних вариантов после склейки получался правильный файл. Но часть данных из прерванной компиляции заменялась старым хвостом, и этим скрывались ошибки. Отдельная проверка обнаружила три отличия в промежутках. Восстановили выделение номеров констант и меток исключений, затем убрали 250 лишних директив `.text`. Последний случай потребовал различать выравнивание кода и выравнивание данных по предыдущей активной секции.

При отключённой трассировке изменённого файла C получили 17,951 с вместо 21,090 с на этапе генерации объекта. Подготовка снимка, обязательный проход с трассировкой по исходному A, компиляция вспомогательного модуля и полная проверка промежутков в эти 17,951 с не входили.

В [другом опыте](warm.py) собрали один вспомогательный модуль заранее по A и проверили две версии файла. Сверка входов, чтение снимка и полный контроль промежутков вошли в замер. Получили **21,078 → 18,392 с** на одной правке и **21,130 → 18,386 с** на двух правках вместе. Каждую версию сравнивали с исходной A, по одному разу. Выигрыш по сумме составил 12,9%. Для проверки независимо выполнили полные сборки с `-c` и `-S` вне таймера. Время GCC в таблице относится к `-c`.

Подготовка поверх уже готового снимка заняла 23,362 с. Вместе с ней два варианта обошлись в 60,141 с против 42,208 с у GCC. Пока она не окупилась. Компилятор всё ещё заново разбирает весь C++ и строит GIMPLE. Для части функций он пропускает переход к RTL и следующие проходы. Ассемблер каждый раз создаёт объектный файл целиком. В установленный компилятор эксперимент не входит.
