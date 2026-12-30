# A permissions edit across QmlPuppetCommunication

## English

**40 exact restores and five rebuilds among 45 clean commands.** The Unix
library target contains 47 translation units. This Mac cross run attempted
all 46 ordinary sources. The sysroot lacked the Linux mkspec needed by
`sharedmemory_unix.cpp`. Both compilers gave the same failure on both versions.
The remaining unit needs Qt's generated `mocs_compilation.cpp`. The available
Qt 6.11.2 generated file required revision 69 while the Qt 6.8.2 headers
required 68. We excluded this unit rather than editing generated code.

The source list comes from the pinned upstream library description. It includes
the Unix shared-memory implementation and excludes its alternative, the test
main and any injected headers. These are serial GNU C++20, -O0, -g invocations
with the flags from the four-file trial. They are independent of a compilation
database. No build files from the project run here.

The only change in the main test switches `QT_FEATURE_permissions` from 1 to
−1 in a private copy of Qt 6.8.2. The initial frontend output was checked
against a clean compile. After the change, decisions came from the original
feature, region and search logs and a fresh check of dependencies. All final
results, including refusals, matched independently compiled versions on status,
diagnostics, exact assembly and depfile bytes. Raw products stay private.

| Clean Mac commands | Count | What was observed |
|---|---:|---|
| Single definition, no read | 40 | Exact output returned from disk |
| Single definition and read | 3 | Recompiled |
| Repeated definition and read | 2 | Recompiled |
| All four pinned configuration headers | 129 flags | 3,497 visible unit/flag pairs |
| Visible pairs with reads | 401 | 18 also had repeated definitions |
| Visible pairs with repeated definitions | 84 | Includes the overlap above |
| Exactly one definition and no other event | 3,030 | Screening count only |

The [report](mac.json.gz) includes per-unit sequences and per-feature counts.
Of 129 names, 125 were visible somewhere and 21 were read. The read hook
records only the first use of a definition. An unseen name is insufficient to
authorize a restore. The four-header counts do not estimate project hit rates.

Only **four distinct sets of readers** occur among those 21 names on the
45 clean commands. Eight names were read by all 45, nine by the same three
commands, two by the same pair and two by the union of those groups.
`permissions` belongs to the last group. [Date strings](../featuredates/README.md)
were read only by the three commands, but the other two still required
recompilation because they visited the header twice. This explains why
both edits restored exactly the same 40 commands. The other 108 names had
no recorded reads, including four that were never visible.

| Serial edit of 45 units | Seconds |
|---|---:|
| Lookup, including input checks | 2.054 |
| Reading, verifying and returning saved output | 0.084 |
| Recompiling five commands | 8.078 |
| Recording those five results | 0.298 |
| Edit total | 10.514 |
| Fresh reference | 54.944 |

The initial traced compilation and fill took 65.581 s separately. Timers omit
initial preparation, individual comparisons, unsuccessful commands and report
generation. This is one edit on one Mac, through assembly only. It does not
measure a cold build, a linker, a full Qt rebuild or time inside an IDE.

### Native Debian x86-64

All 47 commands, including the generated moc unit, succeeded silently.
The same permissions edit returned 41 saved objects and rebuilt six.
Three commands had repeated visits and three more had an observed read.
All edited results matched the fresh controls. **No .o or .d differed
from its original version**, including the six rebuilt pairs. These counts
and timings come from the native run summary. The raw evidence remains
on that host, outside the public Mac report.

| Native serial timing | Nanoseconds |
|---|---:|
| Initial traced compilation | 54,741,517,486 |
| Initial storage | 2,078,998,003 |
| Lookup and input checks | 1,730,098,272 |
| Returning the saved outputs | 40,494,788 |
| Recompilation | 9,396,077,814 |
| Saving rebuilt results | 292,617,672 |
| Edit total | 11,459,288,546 |
| Independent fresh compilation | 53,376,157,303 |

### Assembly labels

All five changed assembly texts matched after a consistent one-to-one
renumbering of **only** the numeric suffixes of `.LFB`, `.LFE`, and `.LLSDA`.
The verifier relates all three families with the same map. ImageContainer
had 185 label groups, 143 moved by −2 and 42 stayed put. This explains how
an ELF object can stay identical even when the assembly text differs.
[Label checks](mac-labels.json) run after the trial. Cache authorization and
byte comparisons never normalize assembly.

### Independent controls

The [additional seven edits](mac-controls.json) always recompile. Version
tagging changed assembly and dependencies on both files checked. Date strings
left ChangeStateCommand unchanged but changed InputEventCommand beyond the
label renumbering, with equal dependencies. Disabling wheel events caused a
compiler diagnostic and an error. The library and XCB edits were harmless on
the checked command despite reads. These seven cases contribute no cache hits.

### Side outputs require a refusal

In a separate tiny C++ test with an unused feature definition, the extra option
`-fdump-go-spec=exports.go` changed the Go output on a sign switch. The log
still contained only the definition, both compilations succeeded silently
and their assembly and dependencies matched. `-E -dM` also exposed the edit.
Both modes and verbose macro debug output remain outside the allowed commands.
The experiment has no general guarantee for plugins or additional outputs.

## Русский

**40 возвратов и пять пересборок среди 45 успешно собранных файлов.** В Unix
цель библиотеки содержит 47 единиц трансляции. На Mac проверены все 46
обычных исходников. Для `sharedmemory_unix.cpp` в кросс-окружении не хватало
`qplatformdefs.h`. Оба компилятора одинаково сообщили об ошибке на обеих
версиях. Последний файл создаёт moc. Доступный на Mac результат Qt 6.11.2
требовал ревизию 69, заголовки Qt 6.8.2 требуют 68. Его исключили.

Список берётся из исходного описания библиотеки для Unix. Исключены
альтернативная реализация общей памяти, проверочный main и дополнительные
искусственные заголовки. Ключи GNU C++20, -O0 и -g взяты из опыта на четырёх
файлах. Команды базы компиляции и сборочные скрипты проекта не выполняются.

В отдельной копии Qt 6.8.2 переключён только `QT_FEATURE_permissions` с 1
на −1. Сначала исходная версия проверена свежей сборкой. Для решения после
правки использованы прежние трассы макросов, файлов и поиска, а зависимости
проверены заново. Для всех итогов, включая отказы, совпали статус, диагностика,
ассемблер и файл зависимостей с независимым контролем. Открытые результаты
содержат хеши, последовательности событий и числа, без файлов сборки.

Из 129 имён видны 125, хотя бы одно чтение есть у 21. Всего видно 3497 пар
«файл и флаг». У 401 пары есть чтение, у 84 повторное определение, 18 входят
в обе группы. У 3030 есть только одно определение. Это предварительный
подсчёт. Трасса отмечает первое обращение к каждой версии определения.
Принятое решение дополнительно требует проверки входов и ограничений команды.

У 21 прочитанного имени оказалось **всего четыре набора читателей**.
Все 45 команд читают восемь имён. Ещё девять читает одна и та же тройка.
Два имени читает одна и та же пара, ещё два читают все пять команд вместе.
В последнюю группу входит
`permissions`. Для [datestring](../featuredates/README.md) чтение видно
только у тройки. Оставшаяся пара всё равно пересобирается из-за повторного
посещения заголовка. Поэтому у обеих правок совпадают все 40 возвратов.
Из 108 имён без чтений четыре не встретились вообще.

Во второй таблице выше дано время для 45 успешных последовательных команд.
Общее время после правки составило 10,514 с, свежий контроль занял 54,944 с. Из времени опыта
2,054 с ушли на поиск и проверку входов, 0,084 с на возврат файлов, 8,078 с
на пересборку и 0,298 с на сохранение новых записей. Исходное заполнение
заняло ещё 65,581 с. Сравнение результатов, подготовка, неуспешная команда и
создание отчёта исключены. Это одна правка до стадии ассемблера, без линковки
и без вывода о времени полной сборки проекта.

### Debian x86-64

Успешно собраны все 47 единиц, включая сгенерированный файл moc. После
такой же правки `permissions` возвращён 41 сохранённый объект. Три команды
пересобраны из-за повторного посещения заголовка и ещё три из-за чтения
макроса. Все результаты совпали со свежим контролем. **Ни один .o или .d
не изменился относительно исходной версии**, включая шесть пересборок.
Правка заняла 11,459 с, свежая сборка 53,376 с. Исходное заполнение
отдельно заняло 56,821 с. Подробные времена приведены в таблице выше.
Это сводка прогона на Debian. Сырые данные остались на стенде, в открытый
отчёт Mac они не входят.

### Локальные метки

У всех пяти изменённых текстов ассемблера различия сводятся к взаимно
однозначной перенумерации суффиксов `.LFB`, `.LFE` и `.LLSDA`. У ImageContainer
из 185 групп меток 143 сдвинулись на −2 и 42 сохранили номера. Это объясняет,
почему объект ELF может остаться прежним. Такой разбор выполняется строго
после сравнения. При проверке и выдаче из кеша все байты должны совпасть
без нормализации.

### Дополнительные правки

В семи отдельных проверках всегда запускались оба компилятора.
`version_tagging` изменил ассемблер и зависимости обоих проверенных файлов.
`datestring` не повлиял на ChangeStateCommand, но изменил InputEventCommand
помимо нумерации меток, при одинаковых зависимостях. Отключение `wheelevent`
дало ошибку компиляции. Правки `library` и `xcb` сохранили результат при
зарегистрированных чтениях. В число возвратов эти пробы не включены.

### Почему исключены дополнительные выходы

На отдельном малом примере с неиспользованным макросом ключ
`-fdump-go-spec=exports.go` привёл к изменению файла Go после смены знака.
В журнале осталась только запись определения, статус успешный, диагностика
пуста, ассемблер и зависимости совпали. В режиме `-E -dM` разница тоже видна.
Оба режима и подробная отладочная информация о макросах исключены. Гарантия
для подключаемых модулей компилятора и произвольных дополнительных выходов
не проверялась.

## Commands / Команды

Python 3.11+. Offline, from the repository root. Проверка из корня проекта
без компилятора и исходников Qt.

```sh
e=next/experiments/regions
f="$e/featurewide"
python3 -B -Werror "$f/test_wide.py"
python3 -B -Werror "$f/verify.py" "$f/mac.json.gz"
```

Use the [Mac frontend](../featuretrace/README.md) with a fresh `WIDE_WORK`.
The two auxiliary commands use the existing output and a new private directory,
respectively. На Mac укажи новый каталог для каждого независимого прогона.

```sh
a="$NEW_CROSS_DIR/obj/gcc/cc1plus"
b="$NEW_FEATURE_DIR/cc1plus"
python3 -B "$f/wide.py" "$a" "$b" "$QMLCOMM" "$WIDE_WORK" --sysroot "$SYSROOT" --frozen
python3 -B "$f/verify.py" "$WIDE_WORK/report.json.gz" --source "$QMLCOMM" --sysroot "$SYSROOT"
python3 -B "$f/labels.py" "$WIDE_WORK" "$WIDE_WORK/labels.json"
python3 -B "$f/controls.py" "$a" "$b" "$QMLCOMM" "$CONTROL_WORK" --sysroot "$SYSROOT" --frozen
```

On Debian use the [native relink](../featurelinux/README.md). The helper runs
the installed Qt 6.8.2 moc on the sole upstream QObject interface and writes
a one-include aggregation unit. A compatible existing `commands_autogen` may
also be supplied. The Linux mkspec is found in its Debian default location,
or pass `--mkspec` with the matching linux-g++ directory. Set `PRIVATE` to the
private Qt package root or `/` if installed. Keep the workspace private.
В Debian используй отдельную сборку, штатный moc и приватные каталоги.
Выгружай только отчёты, в рабочем дереве остаются исходники и пути.

```sh
bash "$f/autogen" "$QMLCOMM" "$AUTOGEN"
python3 -B "$f/wide.py" "$control" "$trace/cxx" "$QMLCOMM" "$WIDE_WORK" --private "$PRIVATE" --autogen "$AUTOGEN" --frozen
python3 -B "$f/verify.py" "$WIDE_WORK/report.json.gz" --source "$QMLCOMM"
python3 -B "$f/controls.py" "$control" "$trace/cxx" "$QMLCOMM" "$CONTROL_WORK" --private "$PRIVATE" --frozen
```
