# Building and editing with lab3

**Twelve linked rebuilds of Qt Creator’s sdktool took 8.41 s with lab3, 16.23 s with ordinary ig++ and 25.13 s with GCC 16.2.** With debug information they took 12.18, 19.48 and 28.96 s. The first edit in an individual file costs extra. Repeated edits benefit most.

[Try the CMake profile](README.md) · [What changed in the compiler](../experiments/layout/) · [Recorded sessions](results/) · [По-русски](#по-русски)

![Clean builds and 12 linked rebuilds of sdktool](sdktool-en.svg)

### Where the time went

- **Two different C++ files.** [The benchmark](mixed.py) changes `main.cpp` eight times and `getoperation.cpp` four times in [Qt Creator 16.0.1](https://github.com/qt-creator/qt-creator/tree/v16.0.1/src/tools/sdktool). Every clean build compiled 25 objects, including two MOC objects. Every edit rebuilt one object and linked the application. We checked the object, dependencies, library, binary and help text after each build.
- **Without debug symbols** the first edit to `main.cpp` cost 1.57 s with lab3 and 1.43 s with ig++ exp2. Seventeen files had shared a header on the clean build. The first change to `getoperation.cpp` could already reuse that work. Across the four sessions the full set of edits ranged from 8.412 to 8.416 s on lab3.
- **With `-g`** lab3 kept each parser private to one file. The first two edits, one per file, paid for both setups. The next ten averaged 0.87 s per edit versus 1.63 s with ig++ exp2, using the median batch duration divided by ten. The initial clean build cost 0.24 s more than exp2. Switching between many files can evict a parser before its next use.

![Editing a multithreaded Qt test and a Qt Quick application](qt-en.svg)

- **Templates, threads and AUTOMOC.** [Six edits](tasks.py) of [the Qt 6.8.2 task tests](https://github.com/qt/qtbase/blob/f1136de66638060b8a1ab9bc0cdf1a91dcb5ec01/tests/auto/concurrent/qtconcurrenttask/tst_qtconcurrenttask.cpp) change a method, a lambda, a priority test, a parameter pack, an atomic operation and a new test slot. The last edit must change the MOC output and run the new slot. QtTest reported 920 passes over 70 executions, including the checked session. At `-Og -g` a clean build of two objects took 0.20 s longer with lab3 than with ig++ exp2.
- **Qt Quick.** We used [64 controls from Qt Declarative](../experiments/qml/inputs.json) in [an application](../experiments/qml/CMakeLists.txt) with 70 objects. The group-only command `igcc-lab build --interactive` shared the opening of 64 generated C++ files. The [eight changes](../launch/edits.py) added and updated a property on Action, Button, CheckBox and ToolButton. Each run checked generated code, resources and the linked program. This workload has a high rate of shared headers.

### Total time for a complete session

Seconds from an empty configured build through all edits, relinks and shutdown. Each number is the median of the complete runs. Time spent writing files, configuring CMake, testing and waiting for input is excluded.

| Workload | GCC 16.2 | ig++ exp2 | lab2 | lab3 | GCC / lab3 |
|---|---:|---:|---:|---:|---:|
| sdktool · -O0 -g0 | 46.67 | 30.38 | 22.93 | 17.78 | 2.62× |
| sdktool · -O0 -g | 54.14 | 35.98 | 36.24 | 28.95 | 1.87× |
| QtConcurrent · -Og -g | 23.50 | 16.43 | — | 12.01 | 1.96× |
| Qt Quick · -O0 -g0 | 58.74 | 39.90 | — | 16.90 | 3.48× |

A shared Ryzen 5 3600 running Debian 13 amd64, two logical CPUs, Ninja `-j2`, mold and Qt 6.8.2. Filesystem caches may be warm. No PCH, unity build, object cache or retained parser at the start. The GCC column uses the [unmodified GNU C++ compiler](../tools/vanilla) selected with `-B`. All sides use the same driver, C++ headers, libraries and linker. The comparison includes the different compiler builds and the time to run the launcher. These small projects do not predict the speed of an entire Qt build.

We rotated the order of four variants for sdktool and three for the Qt workloads. The 50 timed sessions produced 560 successful links, including 510 rebuilds. Separate `--check` sessions recompiled all 119 accelerated results with ig++ exp2 and compared objects, dependency files, diagnostic output and status. The [C++ mode tests](dialects_edit.py) also ran 32 small programs, including all 28 C++ standard spellings in GCC 16.2. They checked 62 accelerated edits. Two edits using the long `--std` option went through the ordinary driver.

**Planning a large project.** On a different host we replayed [8,691 archived Qt commands](../review/QT-GROUPS.md) with 5,599 source prefixes. Reading JSON and selecting tasks took 0.794 s instead of 1.956 s using a single pass and reusing flag checks. Eight timed pairs after one warm-up produced the same 4,808 keys, tasks and order as the simpler selector. This [planning test](database.py) did not build Qt. Only the active slots retain parser state.

**Upgrading.** Lab3 [fixes stale results after changing a header link](../experiments/search/). Close active sessions and start in a fresh build directory. `--check` compares only commands requested by the build system. Restart and rebuild affected targets if a change to a symlink or a new header is invisible to Ninja.

**Rebuilding the package.** We extracted the distributed archive into a fresh directory and ran its rebuild script with two jobs. All seven modified GCC source files, both profiles and the native client matched. The cc1plus and .deb files had different hashes. The executable .text sections also differed. The new build passed the demo, interactive recovery, clock and dialect tests, including both edits per C++ configuration. [Evidence](results/rebuild.json.gz) · [Which bytes differed](../experiments/layout/#what-the-independent-rebuild-reproduced)

### Verify or repeat

From a checkout, Python 3.11 or newer can verify the report tables and charts offline. Run the last command with a directory containing both lab3 downloads and both checksum files. Checking archives also requires `ar`.

~~~sh
python3 -B next/editor/test_editor.py
python3 -B next/editor/test_results.py
python3 -B next/editor/database.py --verify next/editor/results/plan.json
python3 -B next/editor/verify_editor.py
python3 -B next/editor/chart_editor.py
python3 -B next/tools/test_session_report.py
python3 -B next/editor/verify_editor.py --assets "$DOWNLOADS"
~~~

To repeat the benchmarks use two disposable Debian 13 amd64 environments with the [same inputs](../launch/RESULTS.md), Qt Test and Qt Concurrent. Both need igcc 0.5.0 exp2. Set `CREATOR` to the pinned Creator archive, `PLAIN` to the directory with the unmodified GCC 16.2 `cc1plus`, `TREES` to the [bare Qt repositories](../review/QT-GROUPS.md#reproduce), `GCC_SRC` to the GCC 16.2 source directory and `OUT` to a new writable directory. The scripts verify the inputs before reporting a time.

For the sdktool comparison keep lab2 in the first environment and extract the lab3 package into a separate directory. This reproduces both launchers in the same environment. The earlier package is for this fixed test only.

~~~sh
mkdir -p "$OUT"
dpkg-deb -x "$DOWNLOADS/igcc-lab_0.5.1.lab3_amd64.deb" "$OUT/image"
for mode in balanced checked
do
  for profile in lean debug
  do
    python3 -B next/editor/mixed.py "$CREATOR" "$OUT/image" "$OUT/$profile-$mode.json.gz" \
      --profile "$profile" --mode "$mode" --plain "$PLAIN"
  done
done
~~~

Use installed lab3 in the second environment for the remaining measurements.

~~~sh
mkdir -p "$OUT"
git --git-dir "$TREES/qtbase.git" show \
  f1136de66638060b8a1ab9bc0cdf1a91dcb5ec01:tests/auto/concurrent/qtconcurrenttask/tst_qtconcurrenttask.cpp \
  > "$OUT/tst_qtconcurrenttask.cpp"
python3 -B next/experiments/qml/inputs.py --git "$TREES/qtdeclarative.git" --extract "$OUT/controls"
for mode in balanced checked
do
  python3 -B next/editor/tasks.py "$OUT/tst_qtconcurrenttask.cpp" "$OUT/tasks-$mode.json.gz" \
    --mode "$mode" --plain "$PLAIN"
  python3 -B next/launch/edits.py controls "$OUT/controls" "$OUT/controls-$mode.json.gz" \
    --mode "$mode" --plain "$PLAIN"
done
python3 -B next/editor/smoke.py --out "$OUT/smoke.json.gz"
python3 -B next/launch/test_clock.py "$OUT/clock.json.gz"
python3 -B next/launch/languages.py "$GCC_SRC" "$OUT/dialects.json.gz"
python3 -B next/editor/dialects_edit.py "$OUT/dialects-edit.json.gz"
python3 -B next/editor/database.py "$TREES" --record "$OUT/plan.json" --rounds 8
~~~

## По-русски

**Двенадцать пересборок sdktool с линковкой заняли 8,41 с у lab3, 16,23 с у обычного ig++ и 25,13 с у GCC 16.2.** С отладочной информацией вышло 12,18, 19,48 и 28,96 с соответственно. Самая выгодная ситуация — несколько правок подряд в тех же файлах.

[Как запустить](README.md#по-русски) · [Изменения в компиляторе](../experiments/layout/) · [Отчёты](results/) · [Команды для проверки](#verify-or-repeat)

![Сборка sdktool с нуля и 12 правок с линковкой](sdktool-ru.svg)

### На что ушло время

- **Два файла в sdktool из Qt Creator 16.0.1.** [Восемь раз меняли](mixed.py) `main.cpp` и четыре раза `getoperation.cpp`. При сборке с нуля получили 25 объектов, два из них сгенерировал MOC. Каждая правка затрагивала один объект и требовала линковки. Каждый раз проверяли объекты, список зависимостей, библиотеку, программу и её справку.
- **Без отладочных символов** первая правка `main.cpp` заняла 1,57 с у lab3 и 1,43 с у ig++ exp2. На чистой сборке 17 файлов использовали общий заголовок, поэтому уже первая правка `getoperation.cpp` смогла использовать готовый разбор. Четыре серии из 12 правок на lab3 уложились в диапазон от 8,412 до 8,416 с.
- **С `-g`** каждый файл получил свой парсер. Первые две правки ушли в разные файлы, пришлось дважды подготовить состояние. На оставшихся десяти в среднем вышло по 0,87 с у lab3 и 1,63 с у ig++ exp2. Медиану времени этих десяти правок поделили на десять. Чистая сборка с lab3 заняла на 0,24 с больше, чем с ig++ exp2. Если часто переключаться между многими файлами, место в памяти может успеть занять другой парсер.

![Тест QtConcurrent с потоками и приложение Qt Quick](qt-ru.svg)

- **Шаблоны, потоки и AUTOMOC.** [Шесть правок](tasks.py) в тестах QtConcurrent 6.8.2 затронули метод, лямбду, тест приоритета, пакет параметров, атомарную операцию и новый тестовый слот. Последняя правка должна изменить результат MOC, а новый слот — выполниться. За 70 запусков, включая контрольную серию, QtTest зарегистрировал 920 успешных проверок. С `-Og -g` чистая сборка двух объектов у lab3 заняла на 0,20 с больше, чем у ig++ exp2.
- **Qt Quick.** Для [приложения из 70 объектов](../experiments/qml/CMakeLists.txt) взяли [64 компонента из Qt Declarative](../experiments/qml/inputs.json). Команда `igcc-lab build --interactive` использовала общий разбор начала 64 сгенерированных файлов C++. За [восемь правок](../launch/edits.py) добавили и изменили свойство у Action, Button, CheckBox и ToolButton. Проверяли сгенерированный код, ресурсы и работу программы. Здесь особенно много общих заголовков.

### Время всей сессии

Указаны секунды от запуска сборки в пустой настроенной папке до закрытия сессии после всех правок и линковок. В каждой ячейке медиана полных серий. Время настройки CMake, записи файлов, выполнения тестов и паузы на ввод исключены.

| Пример | GCC 16.2 | ig++ exp2 | lab2 | lab3 | GCC / lab3 |
|---|---:|---:|---:|---:|---:|
| sdktool · -O0 -g0 | 46,67 | 30,38 | 22,93 | 17,78 | 2,62× |
| sdktool · -O0 -g | 54,14 | 35,98 | 36,24 | 28,95 | 1,87× |
| QtConcurrent · -Og -g | 23,50 | 16,43 | — | 12,01 | 1,96× |
| Qt Quick · -O0 -g0 | 58,74 | 39,90 | — | 16,90 | 3,48× |

На стенде работал Debian 13 amd64. Использовали два логических процессора Ryzen 5 3600, Ninja `-j2`, mold и Qt 6.8.2. Параллельно на машине могли идти другие задачи. Файловый кеш мог быть прогрет. PCH, unity и кеш объектов отключены. Каждая сессия начиналась без сохранённых парсеров. Для столбца GCC через `-B` выбрали [исходный компилятор C++ из GNU GCC](../tools/vanilla). Драйвер, заголовки, библиотеки и линковщик одинаковы. В цифры входят различия сборок самих компиляторов и затраты на запуск лаунчера. Прогнозировать скорость всего Qt по этим небольшим проектам пока рано.

Для sdktool чередовали четыре варианта, для остальных примеров — три. В 50 измеренных сессиях успешно прошли 560 линковок, из них 510 после правок. В отдельных сессиях `--check` повторили все 119 ускоренных компиляций через ig++ exp2. Сверили объекты, файлы зависимостей, сообщения и коды завершения. [Проверка режимов C++](dialects_edit.py) охватила 32 небольшие программы, в том числе все 28 написаний стандартов в GCC 16.2. Сверили 62 ускоренные правки. Две с длинным ключом `--std` передали обычному драйверу.

**Планирование большого проекта.** На отдельной машине взяли [8 691 команду сборки Qt](../review/QT-GROUPS.md) и начала 5 599 исходников. Один проход с повторным использованием результатов проверки флагов сократил чтение JSON и выбор файлов с 1,956 до 0,794 с. После прогрева провели восемь парных замеров. Совпали все 4 808 ключей, назначений и порядок. В [этой проверке](database.py) сам Qt не компилировали. В памяти остаётся лишь ограниченное число активных парсеров.

**При обновлении с lab2** закрой старые сеансы и заведи новую папку сборки. В lab3 [исправлена ошибка при смене ссылки на заголовок](../experiments/search/). `--check` проверяет только команды, которые запросила система сборки. Если Ninja не заметила новую ссылку или заголовок, начни заново и пересобери затронутые цели.

**Повторная сборка пакета.** Из архива исходников в новой папке запустили сценарий сборки в два потока. Совпали все семь изменённых исходников GCC, оба профиля и нативный клиент. Контрольные суммы cc1plus и пакетов .deb различались. Различалась и секция машинного кода .text. Полученный пакет прошёл демонстрационный пример, восстановление после ошибок, проверку макросов времени и диалектов, включая две правки для каждого режима C++. [Отчёт](results/rebuild.json.gz) · [Какие байты отличаются](../experiments/layout/#что-получилось-при-сборке-из-архива)

[Команды проверки и повторения замеров](#verify-or-repeat) приведены выше. Первый блок работает без установки пакета. Для полного сравнения sdktool старый lab2 нужен только в отдельном окружении с фиксированными исходниками. Остальные тесты запускаются в среде с lab3. При использовании на своём проекте смотри [памятку по разбору отчётов](../../docs/QUICKSTART.md#быстрая-пересборка-с-igcc-lab).
