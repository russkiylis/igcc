# What changes between skipped C++ functions?

On the Linux x86-64 PC, **all three A → C trials were rejected**. The
joined assembly, object, dependency file and diagnostics matched a fresh
build of C in every trial. The separate check of the output that would be
discarded found differences in every mode. Only the local run summary is
recorded here. The raw reports and snapshots stayed on the PC.
[По-русски](#по-русски)

### Results

The [probe](probe.py) applied both [settings.cpp edits](../README.md)
directly to the saved A. It checked 29,805 intervals, from the end of
each original function range starting at function 902 to the next range,
including the final tail. Empty intervals count separately from equal
nonempty intervals.

| Mode | Empty | Equal, nonempty | Different | What changed |
|---|---:|---:|---:|---|
| `observe` | 23,255 | 5,842 | 708 | 652 missing one leading `.section .rodata` directive, 56 other differences |
| `forget` | 23,255 | 6,547 | 3 | 2 `LC-LC`, 1 `other-other` |
| `pool` | 23,255 | 6,547 | 3 | The same three intervals as in `forget` |

* `observe` records boundaries during ordinary replay. `forget` clears
  GCC's `in_section` after each skipped function. This reduced the count of
  different intervals from 708 to 3. Resetting that pointer alone left
  unresolved differences.
* `pool` also runs the complete backend for 630 selected functions whose
  saved ranges **define** a numbered `.LC` label. A reference alone does
  not qualify. The probe checks those new ranges before removing them
  from the interval comparison. **476 of 630 ranges differed**. The first
  differing byte fell in `LC-LC` for 200 and `LEHB-LEHB` for 276. The
  remaining 154 matched. These are separate from the three interval failures.

The paired labels describe where the first different byte fell on each
side. They cannot establish that renumbering alone would repair a range.
The joined output reuses A's saved suffix. This explains how it can pass
the final controls while a newly generated interval differs. Acceptance
requires every interval, the concatenated tail and all recompiled ranges
to agree. No result for the optional `text` mode is recorded here.

### Reproduce on the checkpoint machine

Use the [original files, compiler and A/B/C setup](../README.md#files).
Keep the sealed A, all three per-step reports, the same absolute cache
path and the same headers. From the kit root in Bash, run one mode at a
time. Substitute `forget` or `pool` for `observe` to repeat the other trials.

```bash
s=next/experiments/asmcache/sections
python3 -B "$s/test_probe.py"
mode=observe
python3 -B "$s/probe.py" /work/ide.tar.gz /work/asmcache1 \
  /work/asmcache1-{A,B,C}.json --mode "$mode"
```

For a completed negative result the probe prints JSON with
`"accepted":false` and exits with status 2. A setup failure can also
exit with status 2. Check for the complete JSON and the control receipt.

## По-русски

На ПК с Linux x86-64 **все три опыта A → C закончились отказом**.
В каждом режиме собранные из фрагментов `.s` и `.o`, файл зависимостей
`.d` и диагностика совпали с независимой сборкой C. Расхождения нашлись
в потоке, который при склейке отбрасывается. Здесь приведена сводка
локального прогона. Исходные отчёты и снимки остались на ПК.

[Сценарий](probe.py) применил обе [правки settings.cpp](../README.md)
непосредственно к A. Начиная с функции 902 он проверил 29 805 промежутков
между концом одного сохранённого диапазона и началом следующего, включая
остаток файла после последней функции.

| Режим | Пустых | Непустых совпало | Разошлось | Характер различий |
|---|---:|---:|---:|---|
| `observe` | 23 255 | 5 842 | 708 | В 652 случаях пропала начальная директива `.section .rodata`, ещё 56 отличались иначе |
| `forget` | 23 255 | 6 547 | 3 | 2 `LC-LC` и 1 `other-other` |
| `pool` | 23 255 | 6 547 | 3 | Те же три промежутка, что в `forget` |

В `observe` сценарий только отмечал границы при обычном воспроизведении.
В `forget` после каждой пропущенной функции сбрасывал `in_section`.
Число расхождений сократилось с 708 до 3.

В `pool` дополнительно запустили все проходы генерации кода для 630
функций, в сохранённых диапазонах которых есть определение номерной метки
`.LC`. Одной ссылки для отбора недостаточно. Новые диапазоны сравнили
с сохранёнными до исключения из проверки промежутков. **Разошлись 476
из 630 диапазонов**. В 200 случаях первое отличие получило категорию
`LC-LC`, в 276 случаях — `LEHB-LEHB`. Остальные 154 диапазона совпали.
Эти 476 расхождений считаются отдельно от трёх промежутков.

Категория описывает место первого отличающегося байта с каждой стороны.
По ней нельзя заключить, что для исправления достаточно перенумеровать
метки. При склейке конец файла берётся из A, поэтому совпадение конечных
файлов совместимо с ошибками в отброшенном потоке. Для принятия нужны
совпадения каждого промежутка, их объединённого содержимого и всех заново
сгенерированных диапазонов. Для режима `text` результата здесь нет.

[Команды прогона](#reproduce-on-the-checkpoint-machine) используют снимок A,
три отдельных отчёта A, B и C и прежний абсолютный путь к кешу.
Запускай режимы по одному. При отказе после завершённой проверки сценарий
печатает полный JSON с `"accepted":false` и возвращает код 2. Тот же код
возможен при ошибке подготовки, поэтому проверь наличие JSON и контрольных
сумм результата.
