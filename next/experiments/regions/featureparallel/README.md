# Parallel Qt rebuilds with a warm disk cache

[По-русски](#параллельная-пересборка-qt-с-прогретым-дисковым-кешем)

[**47 objects, 4.60× at two jobs and 2.08× at twelve**](RESULTS.md) after editing a shared Qt header.

How much of the [serial result](../featurelink/) survives when ordinary GCC can also run several compilers? This experiment compares two edits at the same job limits. Each measurement ends when mold finishes linking a runnable consumer.

This Linux experiment uses Qt Creator 16.0.1 QmlPuppetCommunication, 46 Unix C++ sources and the generated moc unit with Qt 6.8.2. It requires the matching reference and instrumented GNU 16 drivers, GNU ar, mold and Python 3.11+. Use the exact [featuredates](../featuredates/) fixture and keep the source, tools, headers and generated files frozen. No PCH, unity build, persistent frontend or background service is involved. The installed compiler does not enable this experiment.

| Edit in the private copy | Consumer | Expected work per cached measurement |
| --- | --- | --- |
| `header` flips `QT_FEATURE_datestring` from 1 to −1 | `event and state 1` | Restore 41 objects with depfiles, compile 6 units |
| `body` also changes the count in `InputEventCommand` | `event and state 7` | Restore 41, compile 6. The edited source already needs compilation |

GCC rebuilds all 47 units after the shared header edit. This is one library, with a controlled set of affected commands. A source-only change, a clean build and running the whole project through Ninja have different costs.

## Reproduce

Run from the checkout root. Point the four input paths and the reference driver at your existing fixture. Use a **new, private** work directory outside the inputs. The runner copies the project and Qt headers there. It never edits the supplied source directory. Pass `--jobs 2` if the process can use fewer than 12 CPUs. Check available memory first.

```sh
lab=next/experiments/regions/featureparallel
python3 -B -Werror -m unittest discover -s "$lab" -v
python3 -B -Werror "$lab/parallel.py" \
  /usr/lib/igcc/toolchains/16/bin/g++ /work/feature1/cxx \
  /work/regions-qt /work/feature-parallel1 \
  --private /work/qthdr1/root --autogen /work/feature-auto1 \
  --frozen --jobs 2 12 --pairs 2
python3 -B -Werror "$lab/verify_parallel.py" /work/feature-parallel1/parallel-2-12-p2.json
```

* `--seed-only` records the initial cache and a separate GCC control. Later repeat the same command with `--resume` in place of `--seed-only` to run the two edits. Without either flag the runner does both. Keep the same paths and scripts. Existing reports are never overwritten.
* `--jobs` sets the maximum number of simultaneous compiler processes per side. The runner records intervals from successful spawn through wait. The reported peak counts overlapping lifetimes, including scheduler waits. It is not a CPU utilization reading. The cached side can only start six compilers even at `-j12`.
* `--pairs` accepts 1, 2 or 4. Two pairs reverse both side order and job-limit order on the second pass. Each side starts a new Python process and rereads disk state. OS page caches may remain warm. A fresh generation of rebuilt entries is written separately and discarded after each comparison. All measurements reuse the original seed.
* The output is `parallel-<limits>-p<pairs>.json` at the work root. Keep it with the exact scripts. The offline verifier rechecks identities, job intervals, edits, decisions, timings and output digests. The tiny unit tests exercise subprocesses with stand-in data and require no Qt. They provide no compiler speed measurement.

## What counts

The commands use the same C++20 Debug flags and working directory as the serial test within the new tree. All jobs have separate `.o`, `.d` and trace destinations. Both drivers receive the same `-o`, `-MT` and `-MF` arguments per unit. The action key binds both commands. Generation metadata also binds each tracing environment. The store adapter rewrites only the dependency target for the original parser, checks the source and restores the exact target and original line wrapping.

The cached time includes tool and input checks, [shared lookup](../featurebatch/), restoration, compiling and recording misses, archive creation and linking. The GCC timer starts with configured commands. The initial cache fill and control have their own counters. Neither side pays for the benchmark interpreter startup, the once-built consumer object or post-link verification. Each pair compares the bytes of all 47 objects and depfiles, ordered archive members, deterministic archive and executable, then checks the program's output. A differing product invalidates the run.

`gcc_ns` and `batch_ns` are median wall times. `paired_speedup` is the median of the individual GCC / cache ratios. A value above 1 means the cache finished sooner. `faster` counts those pairs. The JSON retains all timings in nanoseconds, per-job intervals, lookup breakdown and seed size in bytes. Two pairs are a first check, not a statistical confidence interval.

# Параллельная пересборка Qt с прогретым дисковым кешем

[**47 файлов, ускорение в 4,60 раза на двух потоках и в 2,08 раза на двенадцати**](RESULTS.md#по-русски) после правки общего заголовка Qt.

Сколько останется от [ускорения при сборке в один поток](../featurelink/), если дать GCC и кешу одинаковое число параллельных задач? Для каждого замера секундомер идёт до конца линковки исполняемого файла через mold.

Взяли библиотеку QmlPuppetCommunication из Qt Creator 16.0.1 под Linux. В ней 46 исходников C++ и ещё один файл от moc для Qt 6.8.2. Нужны обычный GCC 16 и его экспериментальная сборка с записью событий, GNU ar, mold и Python 3.11 или новее. Используй входные файлы из [featuredates](../featuredates/). Во время опыта они и инструменты должны оставаться неизменными. Сборка идёт без PCH и unity. Режим доступен только в эксперименте.

* В сценарии `header` меняется общий заголовок Qt. Значение `QT_FEATURE_datestring` переключаем с 1 на −1. Программа должна напечатать `event and state 1`.
* В сценарии `body` дополнительно правим тело функции в `InputEventCommand`. Программа должна напечатать `event and state 7`. Этот файл уже попадал в число шести требующих компиляции.
* Из-за общей правки GCC заново собирает все 47 файлов. Кеш должен восстановить 41 пару из объекта и зависимостей и собрать оставшиеся шесть. Этот опыт не показывает время чистой сборки, изменения только одного исходника или запуска Ninja на всём проекте.

## Как повторить и читать цифры

[Команды выше](#reproduce) запускаются из корня репозитория. Подставь свои пути к инструментам, исходникам и заголовкам. Для результата выдели **новую отдельную папку** за пределами исходников. Туда скрипт скопирует проект и заголовки Qt. Исходную папку он не меняет. Для удаления опыта достаточно убрать рабочую папку, сохранив нужный отчёт.

* `--jobs 2 12` ограничивает число процессов компилятора на каждой стороне. Если процессу доступны меньше 12 логических ядер, оставь `--jobs 2`. Проверь запас памяти. Пик показывает число одновременно запущенных процессов с учётом ожидания. У кеша даже при `-j12` компилируются максимум шесть файлов.
* `--pairs 2` меняет порядок сторон и уровней параллелизма во втором проходе. Допустимы 1, 2 и 4 пары. Каждый замер начинается в новом процессе. Файлы из дискового кеша читаются заново, страничный кеш ОС может оставаться прогретым. Пересобранные файлы не становятся входом для следующего прохода.
* Обычно достаточно одного запуска. Флаг `--seed-only` отдельно создаёт исходный кеш и сверяет его с GCC. Замени флаг на `--resume`, чтобы продолжить опыт в той же папке с теми же скриптами. Существующие отчёты сохраняются.
* Рабочий каталог, параметры C++20 Debug и пути вывода одинаковы для обеих сторон. У каждой задачи свои `.o`, `.d` и журналы. Ключ учитывает обе команды, а сохранённое состояние также учитывает окружение для каждого журнала. Для совместимости со старым разбором `.d` временно заменяем только имя цели, проверяем исходник и возвращаем исходные байты вместе с переносами строк.
* Время кеша включает проверку инструментов и файлов, [общий поиск](../featurebatch/), восстановление, сборку и запись промахов, упаковку библиотеки и линковку. GCC получает уже подготовленные команды. Первое наполнение кеша и контрольную компиляцию считаем отдельно. Запуск Python, однократная подготовка проверочной программы и сверка после линковки во время замера не входят.
* Сверяем байты всех 47 пар `.o` и `.d`, порядок членов архива, сам архив и исполняемый файл. Затем проверяем ответ программы. При расхождении результат отклоняется.

В отчёте `parallel-2-12-p2.json` сохраняются времена в наносекундах, интервалы работы процессов, затраты на поиск и размер исходного кеша в байтах. Сохрани его вместе с точной версией скриптов. `verify_parallel.py` перепроверит отчёт без запуска компилятора. `gcc_ns` и `batch_ns` показывают медианы времени. `paired_speedup` показывает медиану отношений времени GCC к времени кеша внутри каждой пары. Больше единицы означает выигрыш. `faster` показывает, в скольких парах кеш был быстрее. Двух пар хватает для первого сравнения. Автономные тесты с заглушками проверяют логику замера, скорость компилятора по ним оценивать нельзя.
