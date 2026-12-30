# Restoring command slots after a Qt date-string configuration edit

## English

This is a single edit in the Unix QmlPuppetCommunication target from
[the permissions experiment](../featurewide/README.md). The only permitted
change flips `QT_FEATURE_datestring` from 1 to −1 inside a private copy of
Qt 6.8.2. Both entire header versions have fixed digests. This is an experiment
with compiler outputs. It does not rebuild Qt itself or establish that a
program linked with a differently configured Qt would run correctly.

### Mac result through assembly

**40 exact returns and five recompilations among 45 clean inputs.** Two
of the 47 target units were outside this count. No compatible moc output
was available, and both compilers reported the same missing Linux mkspec
for `sharedmemory_unix.cpp` on both versions. All 46 attempted commands
matched their independent controls before and after the edit.

| Initial evidence | Count | Result after the edit |
|---|---:|---|
| One definition, no read | 40 | Returned, all bytes unchanged |
| Read after one definition | 3 | Rebuilt, two assembly files changed |
| Two definitions, no read | 2 | Rebuilt, no output differences |

Only `inputeventcommand.cpp` and `nodeinstanceserverinterface.cpp` changed.
All depfiles stayed identical. The [disk audit](mac-audit.json) reread the
five rebuilt pairs. Renumbering the three local-label families from the
permissions test cannot account for either assembly difference. This does
not establish that the ELF objects or instructions changed.

| Serial Mac time for 45 clean commands | Seconds |
|---|---:|
| Lookup and input checks | 1.938 |
| Return and verification of saved bytes | 0.092 |
| Five compilations | 7.865 |
| Recording those five results | 0.295 |
| Edit total | 10.190 |
| Edit including setup and index load | 10.256 |
| Independent fresh compilation | 51.250 |

The [single run](mac.json.gz) also records 55.900 s for the original
instrumented compilation and fill. The 45 initial and five rebuilt clean
manifests referenced 300 parts. These occupied 195 distinct blobs, plus
one index. Together they totalled 132,344,719 bytes, excluding slot manifests,
the working tree and filesystem overhead. This is one serial edit with
warm files.

### Native Debian x86-64

**41 returns and six recompilations across all 47 clean inputs**, including
the generated moc unit. The trace recorded four readers and three repeated
visits, with one overlap. Repeated visits take precedence, so three commands
were refused for that reason and three more for a read. Two ELF objects
changed, for `inputeventcommand.cpp` and `nodeinstanceserverinterface.cpp`.
All depfiles stayed identical. The outputs matched fresh controls.
The native [audit](audit.py) found changed payloads only in debug and
relocation sections of both objects. **Instruction bytes in the executable
sections of the two .o files stayed identical.** The audit does not resolve
relocations or compare linked executables. The per-command native report
stays on that host.

| Native serial timing | Nanoseconds |
|---|---:|
| Initial traced compilation | 54,742,079,838 |
| Initial storage | 2,077,756,491 |
| Lookup and input checks | 1,725,361,407 |
| Return of saved outputs | 41,397,633 |
| Recompilation | 9,398,938,042 |
| Saving rebuilt results | 292,887,754 |
| Edit total | 11,458,584,836 |
| Edit including setup and index load | 11,623,089,393 |
| Independent fresh compilation | 53,402,919,705 |

### What survives a restart

1. The seed worker compiles every available input with the tracing compiler.
   Each result must match a fresh independent compilation on status, diagnostic
   bytes, output and depfile. The worker writes a final `slots/ready` pointer
   only after completing those comparisons. The worker then exits.
2. A new process reconstructs command and tool identities, loads the index
   from disk and edits the private header at its original path. The source list,
   filenames, working directory, compiler images, flags and fixed environment
   must still match.
3. For each potential hit the worker rechecks stored logs, including the
   selected header's physical identity, all other input bytes and previous
   negative lookups. One visit and a single definition at the selected origin
   are required. Reads, repeated visits and uncertain inputs require
   compilation. The test aborts on an unexpected late rejection or corrupted
   cache entry. It never returns a result on either condition.
4. Every edited result, including a rebuild or a failed command, is checked
   against an independent fresh compile. The control runs first for even
   input indices and second for odd ones. There is no relaxation for local
   label numbers, symbol names, paths, debug data or dependencies.

The first two hexadecimal digits of each key select a subdirectory.
`slots/before` holds one small manifest per command. Only recompilations get
a second manifest under `slots/rebuilt`. The two generations share
`slots/bytes`, which stores content by SHA-256, including identical
dependencies, outputs and logs. An existing blob must match the new bytes
exactly. The completion pointer names the index of initial manifests.
This is a private, trusted, single-writer experiment with frozen inputs.
It does not test concurrent changes, crash recovery, eviction, untrusted
cache writers or arbitrary compiler options. Extra output modes such as
`-fdump-go-spec`, macro dumps, plugins and `-g3` remain excluded.

### Measurement and independent checks

Lookup includes checking the stored evidence, input bytes and missing paths.
Restore includes verifying and writing the product and depfile. Rebuild
includes only the compiler invocation. Publication includes collecting and
recording its results. The main total sums these four steps for commands that
succeeded silently on both versions. Initial compilation, setup, index
loading, control compilations, comparisons, process startup, the edit itself
and report generation are outside that total. A second sum includes setup
and index loading. Every attempted command retains its own times.

`verify.py` checks the public digest records, decision rules and timing
arithmetic. The optional `audit.py` requires the original private work directory.
It validates the stored generations, reads the saved old and rebuilt outputs
and compares their bytes again. It classifies assembly differences using
the separate label check. For x86-64 ELF relocatable objects it reports which
classes of section payloads differ. Relocations are separate from executable
bytes, and a change in a debug section alone is not evidence of a change in
instructions. This diagnostic does not authorize reuse. The public digest
reports alone cannot reconstruct the original files.

## Русский

В Unix-цели QmlPuppetCommunication проверяется одна правка. В личной копии
Qt 6.8.2 значение `QT_FEATURE_datestring` меняется с 1 на −1. Зафиксированы
контрольные суммы обеих версий полного заголовка. Здесь проверяются файлы
компилятора. Совместимость приложения с библиотекой Qt, собранной с другими
настройками, этим опытом не проверяется.

### Результат на Mac до стадии ассемблера

Из 47 единиц цели 45 успешно прошли проверку. Для одного файла не нашлось
совместимого результата moc. Для `sharedmemory_unix.cpp` оба компилятора
на обеих версиях одинаково сообщили об отсутствии заголовка из Linux mkspec.
Все 46 попыток совпали с независимым контролем.

**40 файлов возвращены после перезапуска и пять пересобраны.** В трёх
случаях трасса зафиксировала чтение, ещё в двух повторное определение без
чтения. Изменился ассемблер только у `inputeventcommand.cpp` и
`nodeinstanceserverinterface.cpp`, оба с чтением макроса. Все зависимости
сохранились. При повторной проверке с диска для обеих пар оказалось
недостаточно перенумеровать три семейства локальных меток из предыдущего
опыта. Делать из этого вывод об изменении ELF или инструкций нельзя.

Основное время составило 10,190 с, с подготовкой и чтением индекса 10,256 с.
Свежий контроль занял 51,250 с. Первичная сборка и заполнение отдельно заняли
55,900 с. В 45 исходных и пяти повторных успешных записях 300 ссылок на
195 уникальных фрагментов. Вместе с индексом они занимают 132 344 719 байт
без учёта описаний команд и служебных расходов файловой системы. Это один
последовательный проход с прогретыми файлами.

### Debian x86-64

**41 возврат и шесть пересборок на 47 успешных командах**, включая файл
moc. У четырёх команд было чтение, у трёх повторное посещение заголовка,
одна входит в обе группы. Проверка повторного посещения выполняется первой,
поэтому на каждую причину отказа приходится по три команды. Изменились
объектные файлы `inputeventcommand.cpp` и `nodeinstanceserverinterface.cpp`.
Все файлы зависимостей остались прежними. Выходные байты совпали со свежим
контролем. Проверка обоих ELF обнаружила отличия только в содержимом секций
отладочной информации и релокаций. **Байты машинных инструкций в исполняемых
секциях обоих .o сохранились.** Здесь не применялись релокации и не сравнивались
исполняемые файлы после линковки.

Основное время 11,459 с, с подготовкой и загрузкой индекса 11,623 с,
свежий контроль 53,403 с. Первичная сборка и заполнение отдельно заняли
56,820 с. Точные времена приведены в таблице выше. Отчёт по отдельным
командам хранится только на стенде.

### Что остаётся на диске

Первый процесс записывает результат каждой команды и сверяет его с независимой
сборкой по статусу, диагностике и байтам обоих файлов. Только после всех
сравнений появляется указатель `slots/ready`, затем процесс завершается.
Следующий процесс восстанавливает список команд, сверяет окружение, пути
и компиляторы, читает индекс и меняет заголовок на том же месте.

Для каждой команды в `slots/before` хранится отдельная запись. Пересборка
создаёт новую запись в `slots/rebuilt`. Общие части обеих версий, включая
совпадающие файлы зависимостей, хранятся в `slots/bytes` по SHA-256.
Для подкаталога берутся первые два символа ключа. При повторном сохранении
проверяется совпадение всех байтов.

Возврат требует одного посещения заголовка и одного определения без обращений
к макросу. Заново проверяются сохранённые события, остальные входные файлы
и ранее отсутствовавшие пути. Чтение или повторное включение ведёт
к пересборке. При повреждении хранилища или неожиданной смене входов опыт
останавливается. Для каждой правки обязателен независимый контроль. Порядок
опыта и контроля чередуется. Сравнение строгое, включая номера локальных
меток, отладочные данные и зависимости.

Допускается один процесс записи и стабильное частное дерево входов.
Конкурентная запись, восстановление после аварии и произвольные флаги
не проверяются. Дополнительные выходы `-fdump-go-spec`, дампы макросов,
подключаемые модули и `-g3` исключены.

### Время и проверка

Основное время складывается из поиска с проверкой входов, возврата,
повторной компиляции и записи новых результатов. В него входят только
успешные команды без диагностики на обеих версиях. Отдельно считаются
подготовка и чтение индекса. Первоначальное заполнение, запуск интерпретатора,
сама правка, контрольные сборки, сравнения и отчёт в основное время не входят.

Скрипт `verify.py` проверяет общедоступные суммы, решения и итоги по времени.
Дополнительный `audit.py` заново сравнивает сохранённые пары файлов в исходном
рабочем каталоге. Для ассемблера он отдельно проверяет нумерацию меток.
Для ELF x86-64 различает изменения байтов исполняемых секций, данных,
отладочной информации и релокаций. Смена одних только отладочных данных
не доказывает изменения инструкций. Этот разбор не влияет на выдачу из кеша.
По одним открытым отчётам исходные байты восстановить нельзя.

## Commands / Команды

Use Python 3.11+ from the repository root. Из корня проекта без компиляторов
и исходников Qt можно проверить сохранённые результаты.

```sh
e=next/experiments/regions
d="$e/featuredates"
python3 -B -Werror "$d/test_slots.py"
python3 -B -Werror "$d/test_audit.py"
python3 -B -Werror "$d/verify.py" "$d/mac.json.gz"
```

For a fresh run choose exactly one platform and a new private `DATES_WORK`.
The parent directory must exist. `QMLCOMM` contains the original library's
`QmlPuppetCommunication.cmake`. For explicit process boundaries run the same
command twice with `--phase seed` then `--phase edit`. With no phase argument
the script launches the two workers in order. Для каждого повтора нужен
свежий каталог. Оба процесса работают с одними и теми же путями.

Mac / [cross frontend](../featuretrace/README.md)

```sh
python3 -B -Werror "$d/run.py" "$NEW_CROSS_DIR/obj/gcc/cc1plus" "$NEW_FEATURE_DIR/cc1plus" "$QMLCOMM" "$DATES_WORK" --sysroot "$SYSROOT" --frozen
```

Debian / [native toolchain](../featurelinux/README.md)

Use the same compatible `AUTOGEN` as the [wide test](../featurewide/README.md).
If needed create it once with `bash "$e/featurewide/autogen" "$QMLCOMM" "$AUTOGEN"`.
An explicit `--mkspec` can point to the Qt 6.8.2 linux-g++ directory.
В Debian нужен совместимый moc и корень распакованного пакета приватных
заголовков Qt либо `/`, если они установлены.

```sh
python3 -B -Werror "$d/run.py" "$control" "$trace/cxx" "$QMLCOMM" "$DATES_WORK" --private "$PRIVATE" --autogen "$AUTOGEN" --frozen
```

Both platforms / Для обоих вариантов

```sh
python3 -B -Werror "$d/verify.py" "$DATES_WORK/report.json.gz" --source "$QMLCOMM"
python3 -B -Werror "$d/audit.py" "$DATES_WORK" "$DATES_WORK/audit.json"
```

Only share the two reports. Keep the slots and the working tree private.
Выгружай только два отчёта. В рабочих каталогах остаются исходники и пути.
