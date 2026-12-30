# Which GCC changes make a C++ build faster?

**Start with a clean comparison, then check whether the effect survives a real compiler build.** A faster lookup inside the compiler can help a small example and still make the full binary slower. These directories retain both outcomes. [По-русски](#по-русски)

For the downloadable packages see [setup](../../docs/QUICKSTART.md), the [8,691-compilation Qt build](../results/qt6/) and [lab5 edit sessions](../headers/RESULTS.md). The experiments here use their own controls. A result for an experimental compiler does not change the measured performance of a published package.

## How to read the paired tables

The [comparison tool](paired.py) reads the raw reports for the regular compiler trials. **Negative percentages mean less time.** For a trial time of 990 ms and a control time of 1,000 ms the change is −1%. No numbers in these tables are speedup factors for a complete project.

| Column | Calculation |
|---|---|
| Paired | Median percentage change in elapsed time. Compare the same task in the same round. |
| CPU | Same calculation for the CPU time of the compiler processes. |
| Sum | For each task take the median elapsed time of each compiler. Sum these medians per compiler, then compare the two totals. |
| Omit one input | Repeat the sum calculation without each task in turn. Show the lowest and highest changes. A change of sign points to sensitivity to the input mix. |
| Pair wins | Count individual paired runs that took less time. Ties give no win. |
| Task wins | Count tasks with a lower median elapsed time. |

A single slow task can outweigh wins on several small files. The range from leaving out one input tests that effect. It cannot establish statistical confidence or predict a different machine.

### Measurement conditions

* One Debian 13 computer with an AMD Ryzen 5 3600. One compiler invocation at a time, with no precompiled headers, object reuse or persistent C++ process. Each invocation includes the driver, compilation, dependency generation and assembly. There is no executable link in these comparisons.
* Nine tasks from Qt Creator and QtConcurrent. One source, sdktool's `main.cpp`, also runs with debug information, so there are eight distinct files. Each task has one untimed warm-up round and eight measured rounds. The additional `-O2` sets have four tasks and four measured rounds.
* There are four compiler choices per round. Every choice occurs in each position equally often. Within rounds, each choice immediately follows every other choice equally often. The checker enforces both conditions.
* One type of experiment switches a policy inside the same binary. A separate invocation gathers counters. A second type builds distinct binaries using the same compiler profiles. Linking changes code layout, so even untouched code may run at a different speed.
* The runner compares object bytes, dependencies, exit codes and diagnostics with an independent compiler. Each study checks its own evidence and has a local verification command. Passing a finite set of tests does not cover arbitrary C++.

From this directory, use `python3 -B paired.py --help` for options. A single study can be printed with `python3 -B paired.py hostisa`.

### Experiments

* [Does a compiler built for newer x86 CPUs run faster?](hostisa/)
* [A static library writer tested with 16 Qt Creator edits](archive_index/) · [Empty objects](archive_empty/)
* [A linked rebuild after a Qt configuration change](regions/featurelink/) · [Sharing header checks across a batch](regions/featurebatch/)
* [Lazy expression slots](exprstack/) · [Avoiding unnecessary GIMPLE walks](unshare/)
* [A disk cache for a new edit to a shared header](regions/)
* [Tracking Qt feature switches in libcpp](regions/featuretrace/) · [After a restart](regions/featurelinux/)
* [A numeric template argument shortcut](number/)
* [Three compiler processes, two edits and a compressed disk snapshot](asmcache/)
* [How many Qt headers could be shared across directories?](qtmiss/)
* [Sharing a Qt include through a file's own header](angle/)
* [Keep more files ready for edits at the same Ninja parallelism](pool/)
* [What changes when BOLT is trained on each x86 compiler separately?](hostprofile/)
* [A separate fix for a compiler crash in nested C++20 requirements](packcheck/)

### Further reading

* [Which functions used the CPU?](../review/PROFILE.md) · [Compiler passes](pass_cost/) · [Review ledger](../review/notes.tsv)
* [How BOLT profiles affect the result](retrain/) · [Terminal C++ nodes](terminal/) · [Map lookups](foldmap/)
* [Reuse of C++ headers](qtguards/) · [Saving the first edit](keep/) · [Nested QML directories](qmlpaths/)
* [An incomplete incremental compilation experiment](concurrent/) · [Incorrect results with forced inlining](copied_body/) · [Constant evaluation](constant_use/) · [Comparison bounds](arithmetic/)

## По-русски

**Сначала проверяем идею на небольших входных файлах. Затем проверяем, сохраняется ли выигрыш у отдельно собранного компилятора.** Иногда ускорение одной функции теряется после линковки всего GCC. Здесь сохраняем и удачные, и неудачные опыты.

У готовых пакетов свои замеры. См. [установку](../../docs/QUICKSTART.md#по-русски), [сборку Qt на 8 691 команду](../results/qt6/#по-русски) и [пересборки в lab5](../headers/RESULTS.md#по-русски). Выигрыш экспериментального варианта нельзя автоматически приписывать опубликованному пакету.

### Как читать таблицы

[Скрипт](paired.py) пересчитывает таблицы по исходным замерам. **Минус означает сокращение времени.** Если у контрольного варианта получилось 1 000 мс, а у изменённого 990 мс, в таблице будет −1%.

| Столбец | Как посчитан |
|---|---|
| Пары | Медиана изменения времени в процентах. Сравниваем одну задачу внутри одного круга. |
| CPU | То же самое для процессорного времени. |
| Сумма | Берём медиану времени каждой задачи для каждого компилятора. Складываем медианы по задачам и сравниваем две суммы. |
| Без одного входа | По очереди исключаем одну задачу и заново сравниваем суммы. Показываем минимум и максимум. Если знак меняется, результат чувствителен к составу выборки. |
| Выиграно пар | Сколько отдельных запусков прошло быстрее. Ничья не считается выигрышем. |
| Выиграно задач | Для скольких задач сократилась медиана времени. |

Одна тяжёлая задача может перевесить несколько мелких. Исключение одного входа помогает это заметить. Полученный диапазон не даёт доверительного интервала и не предсказывает время на другом компьютере.

### Условия измерений

* Один компьютер с Debian 13 и AMD Ryzen 5 3600. В каждый момент запускаем одну компиляцию. Без предкомпилированных заголовков, повторного использования объектов и сохранённых процессов C++. Время включает драйвер, компиляцию, формирование зависимостей и ассемблирование. Линковки программы в этих опытах нет.
* Девять задач из Qt Creator и QtConcurrent. `main.cpp` из sdktool собирается также с отладочной информацией, поэтому разных файлов восемь. Для каждой задачи один круг прогрева и восемь кругов измерений. В дополнительных опытах с `-O2` четыре задачи и четыре круга.
* В каждом круге четыре варианта. Каждый одинаково часто оказывается на каждой позиции и сразу после каждого другого варианта. Скрипт проверяет оба условия.
* В одной серии опытов алгоритм выбирается внутри одного бинарника. Счётчики снимаются отдельно. В другой серии компиляторы собраны отдельно с одними и теми же профилями. При новой линковке меняется расположение кода. От этого может измениться скорость даже в нетронутых местах.
* Байты объектных файлов, зависимости, коды завершения и диагностику сверяем с независимой компиляцией. В каждой работе есть команда проверки результатов. Набора успешно собранных примеров недостаточно, чтобы гарантировать совместимость с любым C++.

В этой папке можно запустить `python3 -B paired.py hostisa --lang ru`. Параметры доступны через `python3 -B paired.py --help`.

### Ещё по теме

* [Новые инструкции x86 внутри самого компилятора](hostisa/#по-русски)
* [Статическая библиотека после 16 правок Qt Creator](archive_index/#по-русски) · [Пустые объекты](archive_empty/#по-русски)
* [Пересборка с линковкой после правки Qt](regions/featurelink/#по-русски) · [Одна проверка заголовков на группу файлов](regions/featurebatch/)
* [Стек выражений](exprstack/) · [Пропуск лишних обходов GIMPLE](unshare/)
* [Дисковый кеш и новая правка общего заголовка](regions/#по-русски)
* [Обращения к настройкам Qt в libcpp](regions/featuretrace/#русский) · [После перезапуска](regions/featurelinux/#русский)
* [Ускоренный разбор числовых аргументов шаблона](number/#по-русски)
* [Три процесса компилятора, две правки и сжатое состояние на диске](asmcache/#по-русски)
* [Сколько заголовков Qt можно разбирать совместно в соседних папках](qtmiss/#по-русски)
* [Как разделить работу над общим заголовком Qt](angle/#по-русски)
* [Как оставить больше разборов в памяти при том же числе потоков](pool/#по-русски)
* [Отдельный профиль BOLT для каждой сборки x86](hostprofile/#по-русски)
* [Исправление падения на вложенном requires](packcheck/#по-русски)
* [Где компилятор тратит время](../review/PROFILE.md#по-русски) · [Проходы GCC](pass_cost/) · [Журнал ревью](../review/notes.tsv)
* [Влияние профиля BOLT](retrain/) · [Конечные узлы дерева C++](terminal/) · [Поиск в таблице](foldmap/)
* [Повторное использование заголовков](qtguards/) · [Первая правка](keep/) · [Вложенные каталоги QML](qmlpaths/)
* [Эксперимент с частичной пересборкой](concurrent/) · [Ошибки после принудительного встраивания](copied_body/) · [Вычисления времени компиляции](constant_use/) · [Границы сравнения](arithmetic/)
