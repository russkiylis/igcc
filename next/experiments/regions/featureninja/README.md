# A Qt header edit through CMake and Ninja

**9.421 s with ordinary GCC, 4.724 s with a warm disk cache at 12 jobs.** After changing one shared header, the launcher restored 41 object and depfile pairs and compiled six units. The executable, static library and dependency graph matched GCC. [По-русски](#пересборка-qt-через-cmake-и-ninja)

### Native Debian amd64 result

| Stage | Time, s | Compiler jobs | Restored | Immediate second build |
| --- | ---: | ---: | ---: | --- |
| Record the original state | 10.6944 | 47 | 0 | No work |
| Edit, ordinary GCC | 9.421305 | 47 | 0 | No work |
| Reverse the edit, ordinary GCC | 9.5342 | 47 | 0 | No work |
| Same edit, warm cache | 4.723605 | 6 | 41 | No work |

The measured ratio was **1.99452×** in one GCC-first pair at `-j12`. The 0.543513 s lookup is already included in the warm time. Each build produced 47 compile edges, one archive and one link. Ninja kept 47 valid dependency lists for the objects and one for the executable. The latter was checked against the executable link rule, probe and library and included in the graph comparison. This measures one known edit. [A proposed blind test](HOLDOUT.md) describes how to evaluate unseen changes.

This experiment puts Ninja in charge of rebuilding the [47-unit Qt library](../featureparallel/). CMake defines one static library and an executable linked with mold. Ninja chooses which commands run, limits parallelism, reads the compiler's depfiles and schedules the archive and executable. Each successful build must be followed by a real **no-op**.

The fixed fixture uses Qt Creator 16.0.1 QmlPuppetCommunication for Unix, Qt 6.8.2, GNU 16.2 C++20 Debug and a previously generated moc source. No generator can rewrite files during a pass. A single consumer object is built up front, as in the parallel benchmark. There is no PCH.

## Run

Use an isolated Debian amd64 tree with CMake 3.20+, Ninja, Python 3.11+, GNU ar, mold, both matching drivers and the lab6 launcher. Example paths below refer to a prepared local fixture. Run from the repository root with a **fresh, private, short path** outside the input trees. Keep the source, generated files, headers and tools unchanged throughout. This test edits only a private copy of the Qt header.

```sh
lab=next/experiments/regions/featureninja
python3 -B -Werror -m unittest discover -s "$lab" -v
python3 -B -Werror "$lab/run_graph.py" \
  /usr/lib/igcc/toolchains/16/bin/g++ /work/feature1/cxx \
  /work/regions-qt /work/feature-ninja1 \
  --private /work/qthdr1/root --autogen /work/feature-auto1 \
  --launcher /work/dist/lab6-1/unpacked/usr/bin/igcc-lab-launch \
  --frozen --jobs 12
python3 -B -Werror "$lab/verify_graph.py" /work/feature-ninja1/ninja.json
```

Reduce `--jobs` if memory or available CPUs are limited. Keep the work directory private. It holds the header copy, build products, instrumentation logs inside the store and the local report. The verifier emits aggregate values only. Remove the isolated work directory after saving any needed results.

| Stage | Value of QT_FEATURE_datestring | Action |
| --- | --- | --- |
| seed | 1 | Record all 47 real compiler invocations and their outputs |
| gcc | −1 | Let Ninja rebuild the affected library with ordinary GCC |
| rewind | 1 | Rebuild through Ninja with GCC and verify the initial traced outputs |
| batch | −1 | Reopen the seed from disk, restore 41 entries and compile six |

CMake always calls the same [launcher](../../../launch/client.c). For ordinary builds it immediately executes GCC. For seed and batch, it sends a digest of the actual command, working directory and watched environment to a short-lived local Unix socket. The controller requires an exact match against CMake's database and Ninja's commands. It answers only after both requested files are ready. An unknown or duplicate request invalidates the run. The controller's initial cache lookup covers the whole fixed group. It cannot start a compiler or restore an output until the corresponding Ninja request arrives.

The timer for the comparison ends at Ninja exit. The batch side includes input checks, command binding, disk lookup, endpoint startup, restoration, compiling and saving misses. CMake configuration, probe creation, output comparisons, program execution, the second no-op build and reporting are outside. Ninja keeps its depfiles for inspection with `-d keepdepfile`. Checks cover the exact 47 object and dependency pairs, `ninja -t deps` paths and validity, archive order, archive and executable bytes, the consumer response, and 47 compile edges plus archive and link in the incremental Ninja log.

A no-op must print exactly `ninja: no work to do.` and preserve the identity, size, mode, modification and change times of every object, depfile, archive and executable. Ninja sometimes compacts its log at startup. In that case, only the exact last record of each known target can remain. Changed, missing or extra records invalidate the comparison.

### Local integration check

On macOS, two tiny real C++ files were built with Clang, CMake and Ninja through four passes (1 → 7 → 1 → 7). The last build restored one object and compiled one. All four graph snapshots agreed. Each second invocation did no work. The two original builds and the two edited builds agreed byte-for-byte within their respective pairs, including the archive and executable. The test uses a temporary Python client, simulated Linux peer credentials, a small in-memory store and deterministic archive dates. It checks the graph and transport only. It does not exercise GNU Qt instrumentation or measure a speedup.

This is one fixed-order pair on a shared-header edit. It tests integration with a real graph under known conditions. It does not cover a changing autogen tree, a whole Qt Creator build, or arbitrary compiler commands.

# Пересборка Qt через CMake и Ninja

**На Debian amd64 при 12 задачах время сократилось с 9,421 до 4,724 с.** Из 47 объектов после правки общего заголовка восстановили 41 вместе с зависимостями и скомпилировали шесть. Это **1,99452×** в одной паре с GCC на первом месте. Из 4,724 с на поиск ушло 0,544 с.

| Этап | Время, с | Компиляций | Восстановлено | Повтор сразу после |
| --- | ---: | ---: | ---: | --- |
| Запись исходного состояния | 10,6944 | 47 | 0 | Нет работы |
| Правка, обычный GCC | 9,421305 | 47 | 0 | Нет работы |
| Откат правки, обычный GCC | 9,5342 | 47 | 0 | Нет работы |
| Та же правка, прогретый кеш | 4,723605 | 6 | 41 | Нет работы |

Совпали все объекты, зависимости, архив, исполняемый файл и ответ программы. В графе Ninja проверили 47 списков зависимостей объектов и ещё один для линковки. Для дополнительной записи подтвердили конкретное правило линковки, входной объект программы и библиотеку. Все пути этой записи участвуют в сравнении.

Повторный запуск должен прямо сообщить, что работы нет. У каждого результата сверяем идентификатор файла, размер, режим и метки изменения. Если Ninja при запуске уплотняет журнал, допускается ровно одна последняя строка для каждой известной цели с полным совпадением содержимого. Пропуск, замена или добавление записи проваливают проверку. Это замер заранее изученной правки. Для новых правок подготовлен [отдельный протокол](HOLDOUT.md).

Здесь самой сборкой управляет Ninja. CMake описывает небольшую цель из 47 единиц трансляции библиотеки QmlPuppetCommunication и программу, которая линкуется с этой библиотекой через mold. Параллелизм, порядок команд и отслеживание зависимостей остаются у Ninja. Сразу после каждого прохода повторяем сборку и требуем, чтобы работы для неё уже не было.

Используем тот же набор [из параллельного опыта](../featureparallel/) с Qt Creator 16.0.1, Qt 6.8.2 и C++20 Debug на GNU 16.2. Файл moc уже готов, генераторы во время опыта отключены. Проверочную программу компилируем один раз до замеров. PCH не используется.

[Команды выше](#run) запускаются из корня репозитория. Подставь пути к собственному стенду Debian amd64 и выбери новую короткую рабочую папку вне исходников. Потребуются оба драйвера GCC, запускатель lab6, CMake 3.20+, Ninja, Python 3.11+, GNU ar и mold. Если не хватает памяти или доступных ядер, уменьши `--jobs`. Оставь входные файлы и инструменты неизменными до завершения опыта. Исходные заголовки Qt скрипт не трогает.

1. В `seed` записываем 47 компиляций при исходном значении макроса 1.
2. В `gcc` переключаем `QT_FEATURE_datestring` в частной копии заголовка на −1. Ninja пересобирает библиотеку через GCC.
3. В `rewind` возвращаем 1 и даём Ninja заново собрать библиотеку. Сравниваем результаты с первым проходом до байта.
4. В `batch` повторяем ту же правку заголовка. Открываем исходный кеш с диска. Ожидаем 41 восстановленный объект и шесть компиляций.

CMake запускает один и тот же клиент. При обычной сборке он сразу передаёт управление GCC. В первом и последнем проходах клиент отправляет на временный локальный сокет подпись реальной команды, рабочего каталога и переменных окружения. Скрипт связывает её с базой команд CMake и выводом Ninja. Групповой поиск в кеше проходит заранее, но запись файлов и компиляция возможны только после соответствующего запроса Ninja. Неизвестный или повторный запрос останавливает опыт.

Секундомер идёт до выхода Ninja. Время кеша включает проверку входных данных, подготовку, поиск, восстановление файлов, сборку и сохранение промахов. Настройку CMake, подготовку проверочного объекта, сравнение результатов и повторный холостой запуск считаем за пределами замера. Проверяем все пары файлов, пути и валидность из `ninja -t deps`, порядок членов архива, байты библиотеки и программы, её ответ и число завершённых команд. Ключ `-d keepdepfile` сохраняет файлы зависимостей для сравнения.

### Локальная проверка

На macOS с Clang, CMake и Ninja собрали два крошечных исходника C++ четыре раза подряд при значениях 1 → 7 → 1 → 7. В конце один объект восстановили и один пересобрали. Во всех проходах граф совпал, повторная сборка каждый раз была холостой. Сравнили байты объектов, файлов зависимостей, архива и программы отдельно для каждой пары. Проверка использует тестовый клиент на Python, имитацию Linux-проверки пользователя сокета, временное хранилище в памяти и фиксированные даты архива. Это проверка самого механизма. Скорость Qt по ней оценивать нельзя.

Сам стенд с Qt рассчитан на одну пару в фиксированном порядке при изменении общего заголовка. Она показывает работу через настоящий граф сборки в пределах выбранной библиотеки. На сборку всего Qt Creator, работу с меняющимися файлами autogen и произвольные проекты результат пока не переносим. Рабочую папку с кешем и журналами оставляй на стенде. Проверяющий скрипт показывает только сводные данные.
