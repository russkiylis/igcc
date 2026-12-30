# When can a Qt feature switch be ignored?

## English

**Research probe only.** Twelve of sixteen selected edits passed the filter and
all twelve matched a fresh compilation. One rejection also matched. The sample
was chosen for contrasting macro observations on these four Qt Creator units.
This is neither a project-wide hit rate nor a timing result. Never install an
old object using this filter. It runs three preprocessor modes on both sides of
an eligible edit and always checks a fresh compilation against another compiler.

### Scope and baseline

The Mac cross frontend targets x86-64 Linux. The inputs are Qt 6.8.2 and the four
unmodified sources from `../trial.py`, without its injected header. Runs work
on private temporary copies of the Qt headers. Both the ordinary and regions
frontends must agree byte for byte on assembly, dependencies and stderr, with
the same exit status, at every revision. Standard output must be empty.
There is no assembler, linker or runtime comparison here.

`measure.py` found 129 distinct literal ±1 feature switches in four installed
headers. A sign change changes the width inside a directive. The existing
discarded-digit mask covers none. Of 516 possible unit/feature pairs, 184
belonged to headers absent from the unit's dependencies. The other 332 were
checked against the final macro dump (`-E -dM`). The table counts distinct names
per unit. The last column additionally requires exactly one matching definition
in `-E -dD`.

| Unit | Visible | Seen by -dU | Unseen | Unseen and single definition |
|---|---:|---:|---:|---:|
| ChangeStateCommand | 69 | 8 | 61 | 61 |
| DebugOutputCommand | 69 | 8 | 61 | 61 |
| InstanceContainer | 69 | 8 | 61 | 61 |
| ImageContainer | 125 | 12 | 113 | 80 |
| Total | 332 | 36 | 296 | 263 |

Across units, 125 names were visible and 117 had at least one unobserved
pair. The 263 above are a screening count only. Eight selected fresh edits in
`report.json` left five unseen pairs unchanged, changed two observed outputs
and produced one error. Raw regions records include the changed file length.

### Failure cases and filter

`witnesses.json` has seven small C++ cases. Removing only the edited file's
length leaves identical regions records in all seven. The dependency files
also stay equal. Token pasting and a conditional read were visible to `-dU`.
A definedness test was conservatively visible even though the sign was irrelevant.
An absence in `-dU` allowed three wrong decisions.

* `-g3` exposed the unused definition in assembly.
* A second identical definition became a conflict after the edit, with an
  error under `-Werror` even though the assembly bytes stayed equal.
* A file previously missing at `__has_include` appeared along with the edit.
  The new branch read the switch without including that file.

`gate.py` restricts command options to the reviewed GNU C++20, -O0 family,
with exactly one of `-g0`, `-g`, `-g2`. It pins compiler identities, cwd, arguments,
environment and paths. It accepts one sign switch of a named feature in a
single visit to a plain `qtcore-config.h`. The previous compile must be clean.
The regions search and region logs must be complete. `../direct.py` rechecks
positive inputs and failed searches, including previously absent files.
The definition must be unique in both `-dD` and `-dM` and absent in `-dU`.
The filter compares the entire `-dU` output and the `-dD` output with only that
one definition normalized, retaining line markers. It also checks diagnostics
and depfiles. A positive decision still requires the full independent check.

In `strict.json` the three unused cases with ordinary debug modes passed.
The three wrong decisions above were rejected by options, definition history
and input checks respectively. Ten of thirteen synthetic cases were rejected,
including an extra edit, a second visit, undefinition and changed arguments.

### Four contrasting features

Only four visible names were both observed in one unit and unseen in another.
`contrast.py` switches one at a time in the real header. The original value
is restored before the next edit. Each of the first three units passed on all
four switches. ImageContainer had two definitions of each and failed the
single-visit check. All sixteen dependency files stayed equal.

| QT_FEATURE_ suffix | First three units | ImageContainer after recompile |
|---|---|---|
| sharedmemory | Equal | Error |
| systemsemaphore | Equal | Error |
| permissions | Equal | Assembly changed |
| library | Equal | Equal, conservative rejection |

Feature changes here are isolated frontend probes. They do not establish
that a Qt installation with a modified configuration is linkable or ABI compatible.

### What a compiler experiment would have to record

The GCC 16.2 sources explain why the existing region trace cannot certify
macro non-use. `libcpp/internal.h:741` and `libcpp/macro.cc:4081` report first
use via `used_define` and `used_undef`. `gcc/c-family/c-ppoutput.cc:164` installs
these for `-dU`. A counter on `cb.used` alone misses the `defined` path in
`libcpp/expr.cc:1236`. The default `macro->used` value depends on warning flags
(`libcpp/macro.cc:3927`). Track the selected definition's origin and all
definition changes (`libcpp/directives.cc:676,725`). Refuse stack operations
such as `push_macro` and `pop_macro` on the tracked name (lines 2197, 2227).
Chain existing callbacks. In particular verbose DWARF consumes definitions
in `gcc/c-family/c-lex.cc:92`. Keep the search checks and mandatory fresh
control. This Python prototype does not implement a general macro history or
cover concurrent edits, modules, PCH or arbitrary compiler options.

## Русский

**Это проверяемый опыт.** Разрешены 12 из 16 выбранных правок, все 12 совпали
со свежей компиляцией. Одна отклонённая правка тоже оказалась безвредной.
Четыре признака выбраны по различию обращений к ним в тех же четырёх файлах.
Переносить долю разрешений на весь проект или делать вывод о скорости нельзя.

На Mac два разных `cc1plus` для x86-64 Linux собирают исходные файлы Qt Creator
из `../trial.py` без дополнительного заголовка. Заголовки Qt 6.8.2 правятся
только во временной копии. Каждая версия требует точного совпадения кода
завершения, диагностики, ассемблера и файла зависимостей. Объекты, линковка,
запуск и совместимость Qt после правки конфигурации здесь не проверялись.

В четырёх установленных заголовках найдено 129 числовых `QT_FEATURE_`.
При смене знака меняется ширина числа в директиве. Существующая маска
отброшенных цифр ни один такой случай не покрывает. Из 516 пар «файл и флаг»
184 относятся к неподключённым заголовкам. Для остальных 332 сверена
видимость через `-dM`. В первой таблице выше 36 пар замечены через `-dU`,
296 не замечены, у 263 из них видно ровно одно определение через `-dD`.
Это предварительный отбор. Из восьми отдельных правок в `report.json`
пять сохранили результат, две изменили его и одна привела к ошибке.

Семь небольших примеров в `witnesses.json` дали одинаковые записи regions
после исключения длины изменённого файла и одинаковые зависимости. Склейку
токенов и условное выражение `-dU` поймал. На простом `#ifdef` он перестраховался.
Три опасных случая прошли бы через проверку одного лишь отсутствия в `-dU`.
При `-g3` изменились отладочные данные, повторное определение вызвало ошибку
под `-Werror`, а появление файла для `__has_include` открыло новую ветку.

В `gate.py` разрешён узкий набор ключей GNU C++20 и -O0 с единственным
`-g0`, `-g` или `-g2`. Фиксируются компиляторы, аргументы, окружение, пути
и рабочий каталог. Разрешена единственная смена знака конкретного флага
в однократно посещённом `qtcore-config.h` простой формы. Требуются чистая
исходная сборка, полные трассы и проверка всех входов, включая отрицательные
поиски через `../direct.py`. С обеих сторон нужны единственное определение
в `-dD` и `-dM`, отсутствие в `-dU`, совпадение полных потоков `-dU` и `-dD`
после нормализации одной строки определения в последнем, с сохранением
меток строк. В `strict.json` разрешены только три безопасных случая из 13.
Все три прежних ложных разрешения устранены на этих примерах.

Вторая таблица показывает все 16 проверок на реальном заголовке. Для первых
трёх файлов все четыре флага можно было переключить без изменения результата.
У ImageContainer заголовок посещён повторно, все четыре правки отклонены.
Две привели к ошибке, одна изменила ассемблер, одна сохранила результат.
Все файлы зависимостей совпали.

Ссылки на места в GCC 16.2 приведены выше. Для будущего счётчика нужны
`used_define` и `used_undef`. Один `cb.used` пропускает путь `defined`, а
`macro->used` зависит от предупреждений. Нужно отслеживать происхождение
определения, его замены и отмены, исключать операции со стеком макросов,
сохранять чужие обработчики, проверять поиски и сравнивать со свежей сборкой.
Общий учёт истории макросов в этот прототип не входит. Дерево считается
неизменным на время каждого запуска. Кеш сборки не подключён.

## Checks / Проверки

Python 3.11+. Run from the repository root. Offline checks need no compiler or
Qt tree. The second command additionally verifies input hashes and the count
of switches. Все команды выполняются из корня проекта. Для первой не нужны
компилятор и Qt, вторая дополнительно сверяет исходные файлы и число флагов.

```sh
f=next/experiments/regions/features
python3 -B -Werror "$f/test_features.py"
python3 -B -Werror "$f/test_features.py" --inputs "$SYSROOT" "$QMLCOMM"
```

Fresh runs use new report paths. The two commands with real sources are
expensive. Use the variables from [the cross build](../README.md#reproduce).
Для повторения задай пути из [инструкции для Mac](../README.md#reproduce).
Выходные файлы создаются заново, сохранённые результаты не перезаписываются.

```sh
r=$(mktemp -d)
a="$NEW_CROSS_DIR/obj/gcc/cc1plus"
b="$NEW_CROSS_DIR/trace/cc1plus"
python3 -B "$f/witnesses.py" "$a" "$b" "$r/witnesses.json"
python3 -B "$f/strict.py" "$a" "$b" "$r/strict.json"
python3 -B "$f/measure.py" "$a" "$b" "$SYSROOT" "$QMLCOMM" "$r/report.json"
python3 -B "$f/contrast.py" "$a" "$b" "$SYSROOT" "$QMLCOMM" "$r/contrast.json"
for i in witnesses strict report contrast
do
    cmp "$f/$i.json" "$r/$i.json" || exit 1
done
```
