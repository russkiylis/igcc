# Checking dependencies once per frozen group

## English

**Median lookup time fell from 1.535 s to 0.351 s for the 45 clean Mac
commands.** All six paired rounds were lower with shared input checks.
Every lookup returned the same decision, product identifier and exact
dependency bytes as the ordinary implementation. This measures repeated
lookups on a warm [datestring snapshot](../featuredates/README.md).
No files were restored and no compilation or linking was timed.

| Mac, assembly target | Ordinary | Shared |
|---|---:|---:|
| Median complete lookup | 1,535.05 ms | 351.11 ms |
| Median input inspection within lookup | 1,321.02 ms | 141.02 ms |
| Median time outside input inspection | 212.89 ms | 210.09 ms |
| Calls to stat | 159,966 | 4,089 |
| Negative results included above | 122,143 | 3,496 |
| Whole-file reads and corresponding fstat calls | 18,481 | 578 |
| Bytes read by the input checker | 302,001,406 | 7,906,589 |

The counts describe one untimed replay. They cover the input checker alone,
excluding slot and product files. Reads can hit the OS page cache. Each median
comes from its own six samples. Their sums need not equal the median total.
The median within-round shared/ordinary ratio for complete lookup was 0.228.
Results from the [Mac report](mac.json) are specific to this serial workload.
Do not substitute these times into the original edit or a full build.

### Native Debian x86-64

All 47 clean commands were timed, including the generated moc unit.
Forty-one reached input inspection. All decisions and payloads matched.
Both complete lookup and its input checks took less time with sharing
in all six pairs. The median within-pair ratios were 0.320 for complete
lookup and 0.155 for input inspection. The native checker passed.
The table records its summary. The per-pass report remains on that host.

| Debian, object target | Ordinary | Shared |
|---|---:|---:|
| Median complete lookup | 1,706.74 ms | 545.72 ms |
| Median input inspection within lookup | 1,376.64 ms | 213.58 ms |
| Calls to stat | 229,243 | 5,514 |
| Negative results included above | 190,406 | 4,908 |
| Whole-file reads and corresponding fstat calls | 18,918 | 583 |
| Bytes read by the input checker | 309,243,735 | 7,915,511 |

### What changed

The runner opens the existing, completed store **in place**. The ordinary
path calls [Slots.lookup](../featuredates/slots.py) without modifications
before and after measuring. It checks every product's bytes against its digest,
and compares the decisions and payload hashes to the original report.
On the Mac, all 46 attempted commands are checked, including the one
that failed because a Linux platform header was missing. The timed set contains 45 clean commands. Of those, 40
reach input inspection. Three commands had read the changed macro and
two had included the selected file twice. They still fail the original gate
before inspection. The missing generated moc unit stays outside the Mac run.

Both timed variants run the same lookup bytecode with a local binding for
`direct.inspect`, following [batch/live.py](../batch/live.py). The ordinary
binding calls the original checker. The other uses one
[shared checker](../batch/shared.py) for that group. It remembers stat results
by exact path spelling and file summaries for the lifetime of one call.
Each command still builds its own ordered input fingerprint and checks
its own dependencies, aliases and missing paths. No other command can
supply evidence for a missing dependency. This approach retains the
per-command manifest, feature history, trace and depfile checks.

An untimed comparison checks selected bytes, ordered fingerprints and
physical file identities for every inspected command. Every timed pass
must return the complete ordinary result tuple, including the exact depfile
bytes and product key on hits. The reference product bytes themselves are
read and verified outside the clock. An unexpected late rejection aborts
the replay. There is no fallback compilation inside this experiment.

One pair consists of ordinary and shared passes in alternating order. Each
pass starts with empty inspection tables. The complete lookup timer includes
action hashing, slot and trace reads, proof checks, depfile processing,
dependency validation and disposal of the tables. Setup, index loading,
instrumented counts, comparisons, reference product reads, restoration,
compilation and report generation are excluded. The second timer covers
the nested input checks. No persistent measurement state crosses a pass.

**Freeze the whole tree externally.** Keep paths, files, negative searches,
permissions, symlinks, credentials, tools and mounts fixed until the program
exits. The flag records that precondition. It cannot enforce it. The checks
at both ends cannot detect a temporary change inside a pass. Never run this
on a changing build tree. The native setup queries the specified drivers
for tool identities without compiling a translation unit.

## Русский

**Медиана поиска для 45 успешных команд на Mac снизилась с 1,535 до 0,351 с.**
Во всех шести парах общий поиск был быстрее. Для каждой команды совпали
решение, идентификатор выходного файла и байты зависимостей. Измеряли
повторное чтение готового хранилища после правки `datestring` с прогретыми
файлами. Возврат результатов, компиляция и линковка сюда не входят.
Переносить эти числа на полное время сборки нельзя.

В первой таблице приведены отдельные медианы шести проходов и счётчики
ещё одного прохода без измерения времени. На проверку входов уходило
1,321 с, при общем чтении 0,141 с. Остальные действия заняли 0,213 и
0,210 с соответственно. Вместо 18 481 чтения выполнено 578. Проверка
входов прочитала 7 906 589 байт вместо 302 001 406. Эти числа не включают
записи хранилища и выходные файлы. Часть данных могла поступить из
страничного кеша ОС.

### Debian x86-64

Проверены все 47 успешных команд, включая сгенерированный файл moc.
Проверка входов потребовалась 41 команде. Все решения и возвращаемые
данные совпали. **Медиана полного поиска снизилась с 1,707 до 0,546 с**,
вложенной проверки входов с 1,377 до 0,214 с. Оба измерения оказались
ниже во всех шести парах. Медианы отношений внутри каждой пары составили
0,320 и 0,155 соответственно. Число чтений зависимостей сократилось
с 18 918 до 583, объём с 309 243 735 до 7 915 511 байт. Вторая таблица
выше содержит сводку успешной проверки на Debian. Подробный отчёт остался
на стенде.

### Что проверялось

Хранилище открывается по прежнему пути, без записи. На Mac до и после замеров
обычный `Slots.lookup` проверяет все 46 доступных команд. В их числе один
исходник, для которого в кросс-окружении отсутствует заголовок платформы.
Файл moc на Mac недоступен. В таймер вошли 45 успешных команд. Из них 40
потребовали проверки входов. Ещё три команды читали изменённый макрос,
две посещали заголовок дважды. Обе группы по-прежнему получают отказ
до проверки зависимостей.

Оба варианта используют один и тот же код поиска. Локальная привязка
`direct.inspect` вызывает либо обычную проверку, либо общий код из
`batch/shared.py`. Общие результаты поиска по точному написанию пути
и сведения о файлах существуют только на время одного прохода.
Для каждой команды отдельно проверяются последовательность входов,
зависимости, псевдонимы путей, отсутствие файлов, исходная запись и трассы.

В отдельном проходе сверяются байты выбранного заголовка, отпечаток
входов и физическая идентичность файла. Во всех проходах сравниваются
решения и полные данные, которые возвращает поиск. Для разрешённых команд
это ключ сохранённого результата и байты файла зависимостей. Сам выходной
файл считывается и сверяется с контрольной суммой до и после измерений.
При неожиданном отказе опыт останавливается.

Порядок вариантов чередуется. Общий таймер охватывает расчёт ключей,
чтение записей и трасс, проверку условий, обработку зависимостей и
освобождение таблиц. Вложенный таймер измеряет проверку входов. Подготовка,
чтение индекса, сбор счётчиков, сравнения, выдача файлов и запись отчёта
за пределами измерения.

**На всё время опыта дерево должно быть неизменным.** Зафиксируй файлы,
пути, ранее отсутствовавшие заголовки, ссылки, права доступа, окружение,
точки монтирования и компиляторы. Ключ `--frozen` только подтверждает
это условие. Сверка в начале и конце не исключает временных изменений
внутри прохода. При нативном запуске выполняются только запросы сведений
о компиляторе и ассемблере, без компиляции.

## Commands / Команды

Python 3.11+ from the repository root. Offline checks need no Qt or
compiler. Из корня проекта можно проверить отчёт и малые примеры.

```sh
e=next/experiments/regions
f="$e/featurebatch"
python3 -B -Werror "$f/test_lookup.py"
python3 -B -Werror "$f/check_lookup.py" "$f/mac.json"
```

For a new measurement keep the original [datestring](../featuredates/README.md)
tree exactly where it was, with all tool, source, moc and sysroot paths
unchanged. Provide a new `NEW_JSON` file outside the input and work trees.
Use the same optional `--mkspec` as the original run. Choose one platform.
Для нового замера нужен завершённый опыт `datestring` на прежнем месте
со всеми входами. Новый файл отчёта укажи вне этих каталогов.

Mac

```sh
python3 -B -Werror "$f/measure_lookup.py" "$NEW_CROSS_DIR/obj/gcc/cc1plus" "$NEW_FEATURE_DIR/cc1plus" "$QMLCOMM" "$DATES_WORK" --sysroot "$SYSROOT" --frozen --rounds 6 --out "$NEW_JSON"
```

Debian x86-64

```sh
python3 -B -Werror "$f/measure_lookup.py" "$control" "$trace/cxx" "$QMLCOMM" "$DATES_WORK" --private "$PRIVATE" --autogen "$AUTOGEN" --frozen --rounds 6 --out "$NEW_JSON"
```

Both platforms / Для обоих вариантов

```sh
python3 -B -Werror "$f/check_lookup.py" "$NEW_JSON" --parent "$DATES_WORK/report.json.gz"
```

The checker binds the aggregate report to the original results and scripts.
Rechecking actual paths and bytes requires the private tree. Проверяющий
скрипт сверяет исходный отчёт, версии программ, счётчики, порядок и
статистику. Для повторного чтения байтов нужна исходная приватная копия.
