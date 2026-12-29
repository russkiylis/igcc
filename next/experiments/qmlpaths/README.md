# QML files in nested directories

**7.38 s for a linked application and four edits, down from 12.96 s in lab4.** This case previously slipped through the planner. Qt's generated C++ files were inside `.rcc/qmlcache/views/blocks/` instead of directly inside `qmlcache/`. [По-русски](#по-русски) · [Raw measurements](results/)

| Two jobs, -O0 -g | Clean build | Four edits combined | Whole session |
|---|---:|---:|---:|
| GNU GCC 16.2 | 11.954 s | 6.289 s | 18.243 s |
| ig++ exp2 | 8.293 s | 4.412 s | 12.702 s |
| lab4 | 8.523 s | 4.422 s | 12.960 s |
| Same lab4 compiler with the path fix | 5.321 s | 2.021 s | 7.375 s |

Only the routing rule changes. It recognizes the exact path components `.rcc/qmlcache` below the build root followed by at least one subdirectory and an `_qml.cpp` file. It excludes `-g3`. Generated files can be absent at configure time. The launcher still checks the source and command during the build. This rule is included in [lab5](../../headers/).

We moved twelve [Qt Quick Controls](../qml/inputs.json) into `views/blocks`, ran the real generator and built 19 objects. In the initial build lab4 served zero from a shared parser. The new planner served twelve. Each edit to Action or Button triggered two C++ compilations and a link, with one shared compile. We compared generated files, objects, the executable and the results of running the program offscreen. The application checks resource hashes and loads both edited components.

Four balanced repetitions per compiler on one AMD64 machine, CMake with Ninja, mold, no PCH, unity or object cache. Each column is a separate median. Timings include generation and linking, plus shutdown in the last column. Configuration and testing are outside the clock. A separate `--check` run with duplicated work took 19.08 s.

On the [saved 8,691-command database](../../headers/COVERAGE.md), the planner added 198 QML candidates in 22 groups to the previous 834. The added tasks represent 1.803% of earlier ig++ task time. That is a coverage measurement.

~~~sh
python3 -B test_paths.py
python3 -B verify_paths.py
python3 -B coverage_qml.py
~~~

## По-русски

**Приложение с QML во вложенных папках собралось за 5,32 с против 8,52 с у lab4.** Ещё четыре правки с линковкой заняли суммарно 2,02 с вместо 4,42 с. Это один небольшой проект, медианы четырёх повторов. Таблица выше включает обычный GCC и ig++.

В lab4 планировщик отбирал сгенерированные файлы непосредственно в `qmlcache`. Если в проекте есть, например, `views/blocks/Button.qml`, Qt воспроизводит вложенные каталоги. Теперь распознаём этот вариант внутри каталога сборки. Сам `cc1plus` в этом сравнении одинаковый. Из 19 команд начальной сборки совместный разбор сработал в 12, прежде не срабатывал ни в одной.

Меняли Action и Button. После каждого изменения собирались два объекта и происходила линковка. Сравнили сгенерированный код, объектные файлы, программу и вывод запуска. Программа проверяет содержимое ресурсов и загружает оба изменённых компонента. Отдельный запуск с `--check` занял 19,08 с.

В базе большого Qt-проекта прибавилось 198 кандидатов в 22 группах. На эти команды прежде приходилось 1,803% суммарного времени задач ig++. [Здесь](../../headers/COVERAGE.md#по-русски) описано, как проверить свой проект.
