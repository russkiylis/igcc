# Qt permissions across frontend restarts

## English

A private native extension to [featuretrace](../featuretrace/README.md).
The Debian 13 x86-64 run stops at an ELF object and its depfile. The optional
Mac cross check stops at assembly. No wrapper is installed.

A copy of Qt 6.8.2 is edited in place. Four original Qt Creator translation
units see `QT_FEATURE_permissions` change from 1 to −1, then back. Each pass
sees only the immediately preceding generation, filled and checked afresh.
The second pass reverses the unit order and runs the trial first. The experiment
requires a single physical visit and one definition with no other feature event
in each of the first three units. ImageContainer must have two visits and a
read. Its forced rebuild is timed even when its output stays identical.
Every version must compile silently and have identical products and
dependencies under both compilers.

**Assembly and ELF have different expectations.** For ImageContainer the
Mac cross run changed assembly while the first native Debian run had the
same ELF object and dependency bytes. The separate [wide check](../featurewide/)
found a consistent local-label renumbering in the assembly. The native run
originally stopped on an incorrect assumption that the object had to change.
The updated test requires an unchanged object on Debian and different raw
assembly in cross mode. Both validate exact bytes against the fresh control.
Each bank writes an `effects.json` summary before testing the expected effects.

* `run.py` keeps the index in memory. Private disk entries contain checksummed
  products, dependencies, old header bytes, region, feature and search logs.
* `restart.py` runs four separate Python workers. Only file paths and options
  pass through the parent. The two edit workers reconstruct command and tool
  identities, load the preceding index and verify the stored evidence. No
  compiler, object buffer or in-memory lookup survives a worker exit.
* A lookup rechecks the source, physical identity, all observed input bytes
  and missing searches using `direct.inspect`. Restoration verifies product
  integrity and writes the two output files. A miss compiles a new object
  with tracing and records a new entry. The verdict comes before a required
  independent comparison of the complete bytes.
* Edit totals include lookup, restoration, miss compilation and entry writes.
  The four fresh controls are timed separately. Initial fill, independent
  validation and preparation stay outside the edit sum. Restart reports also
  include worker setup (tool and source checks), index load and a sum with
  both of these. This sum excludes Python interpreter startup and imports.
  Durations are serial monotonic wall nanoseconds.

Use dedicated, frozen and trusted inputs. The protocol rejects ambiguous
changes or aborts the experiment. It is scoped to the pinned four sources,
one header and fixed options. It does not cover arbitrary assembler inputs,
plugins, linking, moving the workspace or changing it during an operation.
Only export `report.json`. The work tree contains local paths, Qt headers and
compiled code.

## Русский

Отдельное расширение [featuretrace](../featuretrace/README.md). В Debian 13
x86-64 проверяются объект ELF и его зависимости, в режиме Mac с кросс-компилятором
проверка останавливается на ассемблере. Установленный компилятор не меняется.

Во временной копии Qt 6.8.2 переключается `QT_FEATURE_permissions` с 1 на −1
и обратно. В обоих проходах доступна только непосредственно предшествующая
версия, которую отдельно собирают и проверяют. Во втором меняется порядок
команд и первым выполняется опыт. Для трёх файлов обязателен один вход в
физический заголовок и единственное определение без обращений. ImageContainer
должен посетить заголовок дважды и прочитать макрос. Пересборка обязательна
даже при совпадении результата. Обе сборки каждой версии должны пройти без
диагностики и совпасть побайтно по результату и зависимостям.

**Ассемблер и ELF проверяются отдельно.** У ImageContainer на Mac изменился
текст ассемблера, а при первом запуске в Debian объект ELF и зависимости
совпали. Отдельная [проверка библиотеки](../featurewide/) показала, что в
ассемблере поменялись номера локальных меток. Исходное ожидание изменения
объекта остановило опыт. Теперь требуется одинаковый объект в Debian и
разный ассемблер в кросс-режиме. Сравнение с независимым компилятором
остаётся побайтным. В каждом каталоге записей до проверки ожиданий создаётся
сводка `effects.json`.

* В `run.py` индекс остаётся в памяти. На диск записываются результаты,
  зависимости, прежний заголовок, три трассы и их контрольные суммы.
* В `restart.py` четыре отдельных запуска Python. Родитель передаёт только
  пути и аргументы. После завершения процесса следующий проверяет инструменты
  и команду, восстанавливает индекс и сверяет трассы по данным с диска.
* При поиске заново проверяются исходник, физический файл заголовка, байты
  остальных зависимостей и отрицательные поиски через `direct.inspect`.
  При возврате проверяется целостность результата и записываются оба файла.
  Промах приводит к новой компиляции с трассой и записи результата.
* Время правки складывается из поиска, возврата, компиляции при промахе
  и записи новой версии. Четыре свежие сборки измеряются отдельно. Время
  подготовки, заполнения кеша и независимой проверки в сумму не входит.
  Для перезапуска сохранены дополнительные времена сверки инструментов и
  исходников, загрузки индекса, а также сумма с этими расходами. Запуск
  интерпретатора и импорт Python в неё не входят. Единицы отчёта — наносекунды.

Нужны доверенные файлы, которые не меняются во время каждого этапа.
Проверка ограничена четырьмя исходниками, одним заголовком и заданными ключами.
Произвольные внешние входы ассемблера, плагины, перенос рабочего дерева и
линковка здесь не проверяются. Переноси только `report.json`. В рабочем
дереве остаются локальные пути, заголовки Qt и скомпилированный код.

## Commands / Команды

Python 3.11+. From the repository root the offline tests need no compilers.
Из корня проекта офлайн-тесты работают без компиляторов.

```sh
e=next/experiments/regions
f="$e/featurelinux"
bash -n "$f/build"
python3 -B -Werror "$f/test_linux.py"
```

For Debian keep the original paths of the igcc native build, its profile
and existing object files. The script generates only the selected libcpp
and include-path units, a checksum and a new frontend. It uses a private copy
of the existing ThinLTO cache when available. Use the original Qt Creator
QmlPuppetCommunication directory for `QMLCOMM`. Set `PRIVATE` to the extracted
Qt private package root or `/` if installed. All output directories must be new.

В Debian сохрани пути готовой сборки native и её профиля. Скрипт пересобирает
выбранные файлы libcpp и incpath, контрольную сумму и новый фронтенд. Если
есть кеш ThinLTO, используется его отдельная копия. В `QMLCOMM` нужен путь к
исходной папке QmlPuppetCommunication. В `PRIVATE` укажи корень распакованного
приватного пакета Qt или `/`, если он установлен. Каталоги результатов должны
быть новыми.

```sh
work=/work
trace="$work/feature1"
control=/usr/lib/igcc/toolchains/16/bin/g++
JOBS=2 bash "$f/build" "$work" "$trace"
python3 -B "$f/run.py" "$control" "$trace/cxx" "$QMLCOMM" "$work/feature-run1" --private "$PRIVATE" --frozen
python3 -B "$f/restart.py" "$control" "$trace/cxx" "$QMLCOMM" "$work/feature-restart1" --private "$PRIVATE" --frozen
python3 -B "$f/verify.py" "$work/feature-run1/report.json" "$work/feature-restart1/report.json"
```

For an explicit break between processes run `restart.py` with the same
arguments and a new work path, once per phase in order. Чтобы вручную
остановиться между этапами, задай новый путь опыта и вызывай `restart.py`
с теми же аргументами, каждый раз добавляя один ключ из следующего списка.

1. `--phase seed-a`
2. `--phase edit-b`
3. `--phase seed-b`
4. `--phase edit-a`

The optional Mac check uses `--sysroot "$SYSROOT"` instead of `--private`,
the ordinary cross `cc1plus` and the separate [featuretrace](../featuretrace/)
binary. Для проверки на Mac передай два кросс-фронтенда и `--sysroot`.
