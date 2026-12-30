# Skipped decimal edits in Qt 6.8.2

**14 of 471** distinct pairs of a Qt Creator translation unit and a public Qt
header had at least one eligible decimal position. In three real Qt header
edits, the direct check reused assembly in three of eight deliberately selected
configurations. All three matched a fresh compilation. Neither figure measures
a real project's hit rate or speed. [По-русски](#по-русски)

## What the four unmodified sources covered

[The probe](probe.py) compiles the same four Qt Creator 16.0.1 sources as
[the parent experiment](../README.md) with C++20, without injecting a header
or changing any project file. It counts each resolved header once per
translation unit. The inventory includes 429 regular, non-symlink `.h` files
directly under QtCore, QtGui, QtConcurrent and QtTest in the supplied sysroot,
plus 53 project headers one directory below the source root. Forwarders
without an extension and nested private headers are outside this count.

| Source | Qt headers seen | Eligible Qt headers | Eligible positions | Project headers seen |
|---|---:|---:|---:|---:|
| changestatecommand.cpp | 113 | 3 | 38 | 3 |
| debugoutputcommand.cpp | 108 | 3 | 38 | 1 |
| instancecontainer.cpp | 107 | 3 | 38 | 2 |
| imagecontainer.cpp | 143 | 5 | 47 | 2 |
| Total across units | 471 | 14 | 161 | 8 |

All four included eligible positions in `qalgorithms.h` (32), `qmath.h` (5)
and `qarraydata.h` (1). The image case also included
`qcoreapplication_platform.h` (1) and `qrgba64.h` (8). The 161 positions
include repeats across units. None of the eight observed project-header
pairs qualified. No conclusion follows for headers outside these units.

Of the other 457 Qt pairs, 377 lacked a recorded discarded decimal, 45
failed the single-visit or file identity check, 29 had unsupported source
bytes and 6 had a rejected token boundary. One bad position can disqualify
the entire header. In particular, all 129 plain numeric `QT_FEATURE_`
definitions found in the inventory are directives. This experiment admits
only discarded ordinary tokens. It cannot reuse a change to such a definition.

## Fresh edits in disposable copies

The three experiments change exactly one decimal in a copy of each installed
header. The values test invalidation and are not suggested upstream changes.
The same option set is used before and after each individual edit. The
[record](report.json) contains counts, SHA-256 identities and outcomes. The
new consumers in the probe are small API tests. Only the two rows named
`creator` in the math test compile the original Qt Creator source.

| Header and line | Consumer | Outcome after the edit |
|---|---|---|
| QtCore/qmath.h 339, 1 → 2 | qNextPowerOfTwo and ChangeStateCommand in C++17 | Both skipped the edited C++20 branch and reused the old assembly. |
| Same | Same two sources in C++20 | Both missed. Assembly changed only for the direct API call. |
| QtConcurrent/qtconcurrentiteratekernel.h 73, useVectorThreshold 4 → 5 | blockingMapped or its serial fallback | Enabled mode missed and changed assembly. With QT_NO_CONCURRENT the trace had one visit, six eligible positions and a verified hit. |
| QtConcurrent/qtconcurrentreducekernel.h 50, ReduceQueueStartLimit 20 → 21 | Queue limit or a fallback value | Both configurations missed. The header was visited twice in each. The serial assembly stayed unchanged. |

Each case starts with its own exact entry. Lookup for the unseen edit runs
before either fresh compilation of that version. A fresh reference and a
traced compiler must both exit successfully with no diagnostics and identical
assembly and dependency bytes. Any hit must equal those bytes. Dependency
files stayed unchanged across all eight edits. This arm64 Darwin run targets
Linux x86-64 with GCC 16.2 at `-O0 -g`. It stops at assembly. No timing,
object files, linkage or runtime results are claimed here.

## Reproduction

Python 3.11 or later can check the pinned report offline from this directory.
The optional reproduction uses both cross-compiler executables and the
unmodified Qt Creator source root and Debian sysroot described in the
[parent instructions](../README.md). The sysroot also needs QtConcurrent
and QtTest for the recorded inventory. Use an unused destination. The test
checks all measured data and permits different hashes for rebuilt compilers.

```sh
python3 -B -Werror test_coverage.py
python3 -B probe.py "$CONTROL" "$TRACE" "$SYSROOT" "$QMLCOMM" "$NEW_RESULT"
python3 -B -Werror test_coverage.py --report "$NEW_RESULT" --sources "$SYSROOT" "$QMLCOMM"
```

## По-русски

В четырёх неизменённых файлах Qt Creator 16.0.1 на C++20 нашлось **14 из 471**
пар «единица трансляции и публичный заголовок Qt», где можно проверить хотя бы
одну пропущенную цифру. В каждый исходный файл входил свой набор заголовков.
Внутри одной компиляции повторные пути к одному заголовку учитывались один раз.
Искусственного заголовка и принудительного включения здесь нет.

В первой таблице указаны результаты по файлам. В исследованном наборе 429
публичных `.h` из четырёх модулей Qt 6.8.2 и 53 заголовка проекта. В число
проверенных пар вошли только прочитанные заголовки. Пять разных заголовков
Qt дали 161 допустимую позицию с учётом повторов между компиляциями.
Среди восьми пар с собственными заголовками проекта подходящих мест нет.

Для 377 пар с Qt трасса не записала пропущенного числа. Ещё 45 не прошли
проверку единственного посещения и идентичности файла, 29 содержали сложные
для разбора данные, у 6 не подошли границы чисел. Одной неподходящей позиции
достаточно для отказа по всему заголовку. Все 129 найденных числовых
определений `QT_FEATURE_` находятся в директивах препроцессора. Текущий
механизм такие правки не обслуживает.

Во второй таблице приведены три отдельные правки в одноразовой копии Qt.
Для `qmath.h` в C++17 повторное использование подтвердилось и у обычного
вызова API, и в исходном ChangeStateCommand. В C++20 оба случая потребовали
перекомпиляции, хотя ассемблер изменился только у вызова API.

Для проверки настоящего порога `useVectorThreshold` один небольшой пример
использует QtConcurrent::blockingMapped или последовательный обход при
`QT_NO_CONCURRENT`. После замены 4 на 5 первый вариант дал новый ассемблер,
второй смог вернуть прежний. У соседнего порога `ReduceQueueStartLimit`
замена 20 на 21 в обоих случаях потребовала компиляции из-за двух посещений
заголовка. У последовательного варианта ассемблер при этом не менялся.

Для каждой версии исходный и экспериментальный GCC запускались заново.
Проверялись успешный статус, отсутствие диагностики и побайтное совпадение
ассемблера и зависимостей. Все три возврата из восьми специально подобранных
проверок совпали с контролем. По этой выборке нельзя оценивать долю попаданий
или ускорение сборки. Проверка заканчивается на ассемблере для Linux x86-64.

Команды приведены выше. Первая сверяет сохранённый отчёт без компилятора и
исходников. Остальные повторяют опыт с двумя готовыми `cc1plus`, исходным
каталогом Qt Creator и системными заголовками. Для нового отчёта нужен
свободный путь. Временные копии удаляются после проверки.
