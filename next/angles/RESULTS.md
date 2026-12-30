# Qt Creator with igcc-lab lab6

**On an old Core i3, the packaged compiler built a 48-object Qt Creator component in 78.35 seconds. Four source edits with a relink after each took 12.49 seconds in total.** Our ordinary GNU GCC 16.2 control took 132.20 and 26.95 seconds. That is **1.69×** and **2.16×** on this component. [Try lab6](README.md) · [По-русски](#по-русски)

![Clean build and four edits on two different CPUs](lab6-en.svg)

### Which change helped?

The new `--angles` rule lets multiple source files share work when each includes its own header and the headers start with the same `#pragma once` and `#include <QMetaType>`. The compiler checks the bytes it consumed before letting a second file reuse that work. It starts a new parser or goes through normal compilation if sharing is unavailable. [C++ source](../../compiler/lab6/libcpp/lex.cc) · [Rule and eligibility survey](../experiments/angle/)

Of the 48 C++ jobs, 29 used the sharing path. Eleven started new parsers, eighteen reused one. All four changes reused live state. Lab5 had no shared jobs on the clean build and could still retain individual files for edits. Against lab5, lab6 saved **11.94 s (13.2%)** on the clean build and **3.78 s (23.3%)** across the four edits on Intel. Gains against GNU include previous igcc optimizations.

| Intel Core i3 M 380, seconds | Clean, median | Range | Four edits, median | Range |
|---|---:|---:|---:|---:|
| GNU GCC 16.2 | 132.20 | 132.09–132.68 | 26.95 | 26.85–27.26 |
| ig++ exp2 | 89.95 | 89.86–90.22 | 20.68 | 20.57–20.92 |
| igcc-lab lab5 | 90.29 | 90.27–90.40 | 16.27 | 15.90–16.37 |
| igcc-lab lab6 | **78.35** | 78.24–78.41 | **12.49** | 12.35–12.64 |

**Less memory or shorter edits?** In a separate forward/reverse test on Intel, `--trim` dropped the median maximum idle PSS of the retained parsers from **570.2 to 301.4 MiB**. Clean times were 78.26 and 78.24 s, but four edits grew from 12.65 to 14.45 s. This measures memory held between builds. The peak during compilation can be much higher. [More idle slots](../experiments/pool/) can help edits spread over more files, at the cost of more memory.

### Scope and controls

* **Core i3** used [the files extracted from the lab6 deb](intel/results/). **Ryzen** used [the native prototype](../experiments/angle/results/) with the lab5 launcher and a modified planner. Both use the same `cc1plus` bytes. A [separate run](results/installed.json.gz) on Ryzen exercised the packaged CLI and outputs. The Ryzen bars show prototype timings.
* [QmlPuppetCommunication](https://github.com/qt-creator/qt-creator/tree/v16.0.1/src/libs/qmlpuppetcommunication) from Qt Creator 16.0.1, Qt 6.8.2, [standalone CMake target](../experiments/angle/project.cmake), C++20 `-O0 -g`, Ninja `-j2`, mold. All four variants use matching flags, includes, driver and libraries. GNU uses a stock 16.2.0 frontend built from source. No PCH, unity or object cache. No assumption of a cold OS file cache.
* Four runs per variant in rotating order. Timing starts after configuration with an empty output tree. It includes compilation, static archive creation and linking. Four successive changes alternate between two real methods during the same session. Each rebuilds one object, updates the archive and relinks. The test program must return a new answer each time. Inspection and session shutdown are outside the two columns.
* Both lab versions used `--overlap`, lab6 also used `--angles`. Separate `--check` runs compile eligible objects twice for verification. The timed runs compare object bytes, dependencies, archives, executables and program output within each build directory. This favorable component does not predict the time for the entire IDE or for projects with different include patterns.

### What about all 8,691 Qt compilations?

**The angle-bracket rule added no groups in Qt itself.** The 48-file Qt Creator result above depends on the structure of those sources. On a separate [Qt 6.8.2 build](../results/qt6/), the useful option for the planner was `--guards`. Adding `--angles` left every group unchanged, with and without `--guards`.

| Planned mode | Groups | Commands in groups | Share of earlier compilation time | Possible reuses in the interval model |
|---|---:|---:|---:|---:|
| Default | 97 | 1,089 | 10.79% | 498 |
| `--minimum 2` | 213 | 1,321 | 13.98% | 507 |
| `--guards` | 197 | 1,716 | 22.37% | 772 |
| `--guards --minimum 2` | 415 | 2,152 | 29.17% | 810 |

The [eight plans](results/qt-plans.json) simulate a switch to ig++ on an existing compilation database. The planner reads up to 8,193 bytes from selected source files and headers. It identifies generated QML jobs by path. The percentages use the sum of the ordinary ig++ Ninja compilation intervals at `-j10`. They say how much earlier work fell into eligible files. The compiler still has to check each request, compile its unique code and produce the object.

**Why 436 more candidates only add 38 possible reuses in this model.** Lowering the threshold with `--guards` added 218 pairs. In 180 pairs the two compilations overlapped. The [model](qt_plans.py) keeps the original times fixed, holds all parsers indefinitely and only reuses one after its job finishes. The remaining 38 pairs each allow one reuse. A real session can change the timing and evict a parser. This calculation predicts neither elapsed time nor speedup. [Try the planner on your own build](../../docs/QUICKSTART.md#faster-rebuilds-with-igcc-lab).

To repeat the plan from [the seven local Qt repositories](../review/QT-GROUPS.md), add `--git PATH` to the `qt_plans.py` command below. Otherwise it checks the saved decisions and intervals offline.

### Additional checks

In the [CMake dialect test](results/standards.json.gz), GNU GCC 16.2, ig++ exp2 and lab6 built and ran 32 small programs that link C++ against a C library. We exercised every one of the 28 C++ spellings in GCC 16.2's `c.opt`, the default, `-ansi`, two competing standard flags and `--std=c++17`. The session checked 93 shared objects independently. The long option took the direct path for all three of its objects. The programs, objects and recorded dependencies matched. These examples check command handling and selected features from C++98 through C++26. They do not establish full language conformance.

The [Intel](intel/results/cases.json.gz) and [Ryzen](../experiments/angle/stress/results/cases.json.gz) tests each cover 368 requests. They include 140 successes, 16 expected compiler errors with the same diagnostics, and 212 inputs the experimental path deliberately declined. Refusals are counted separately. In ordinary use they require the normal compiler.

### Independent package build

An offline [rebuild on the Core i3](results/rebuild.json) from the source archive produced a **byte-identical amd64 deb**. We verified 83 inputs from the unpacked source manifest, nine changed C++ files, the aggregate digest of the 798 base object files, and the C++ compiler before and after BOLT. The deb SHA-256 is `0619e9e9f3f622963d4af6d12519eceb10b1cc45baed9fc9de39ca61798c3251`. This test used the same tool versions, profiles and paths.

The first attempt exposed a packaging issue. Two filesystems can report different physical usage for the same files. The [package script](package) now rounds each file up to a whole KiB and adds one KiB per directory for `Installed-Size`. The [verifier](verify_lab.py) checks the size and all 34 installed files. The compressed payload (`data.tar.xz`) stayed byte-identical after the metadata fix.

To repeat it, use a prepared, trusted [Debian build root](README.md#rebuild-from-source) with igcc exp2 and merged `/usr`. Run from the checkout as a regular user with unprivileged user namespaces and bubblewrap available. Set `BWRAP` to the executable path if it is installed outside `/usr/bin`. Keep both the source tarball and the deb in the downloads directory. Use a new output directory and report file.

~~~sh
assets=/path/to/downloads
source="$assets/igcc-lab_0.5.1.lab6_amd64_source.tar.xz"
bash next/angles/isolate /path/to/debian-root "$source" lab6-repeat &&
  python3 -B next/angles/verify_rebuild.py --build lab6-repeat \
    --dist "$assets" --out lab6-repeat.json
~~~

From the repository root, the following commands validate the saved data. They do not time a new build.

~~~sh
python3 -B next/angles/verify_lab.py
python3 -B next/angles/verify_compare.py
python3 -B next/angles/qt_plans.py
python3 -B next/angles/verify_standards.py
python3 -B next/angles/verify_rebuild.py
python3 -B next/angles/chart.py --check
~~~

## По-русски

**На старом Core i3 с пакетом lab6 компонент Qt Creator из 48 объектных файлов собрался за 78,35 с. На четыре последовательных изменения с линковкой ушло 12,49 с.** У обычного GNU GCC 16.2 получилось 132,20 и 26,95 с. На этом компоненте ускорение составило **1,69×** и **2,16×**. [Как запустить lab6](README.md#по-русски)

![Чистая сборка и четыре правки на двух процессорах](lab6-ru.svg)

### За счёт чего быстрее

У каждого класса свой заголовок, но сразу после `#pragma once` у многих стоит одинаковый `#include <QMetaType>`. С флагом `--angles` компилятор может разобрать это общее начало один раз для нескольких файлов. Перед повторным использованием он сверяет уже прочитанные байты. Если продолжить нельзя, он запускает новый разбор или обычную компиляцию. [Изменённый исходник на C++](../../compiler/lab6/libcpp/lex.cc) · [Правило и статистика по исходникам](../experiments/angle/#по-русски)

Из 48 заданий C++ в общие группы попали 29. В 11 случаях понадобился новый процесс разбора, ещё в 18 смогли использовать уже запущенный. Все четыре правки использовали сохранённое состояние. В lab5 в этом тесте общих групп при чистой сборке не было, но отдельные файлы при правках он запоминал. **По сравнению с lab5** выигрыш на Intel составил **11,94 с (13,2%)** при чистой сборке и **3,78 с (23,3%)** за четыре пересборки. В прирост относительно GNU входят и предыдущие изменения igcc.

| Intel Core i3 M 380, секунды | С нуля, медиана | Разброс | Четыре правки, медиана | Разброс |
|---|---:|---:|---:|---:|
| GNU GCC 16.2 | 132,20 | 132,09–132,68 | 26,95 | 26,85–27,26 |
| ig++ exp2 | 89,95 | 89,86–90,22 | 20,68 | 20,57–20,92 |
| igcc-lab lab5 | 90,29 | 90,27–90,40 | 16,27 | 15,90–16,37 |
| igcc-lab lab6 | **78,35** | 78,24–78,41 | **12,49** | 12,35–12,64 |

**Меньше памяти или быстрее правки?** В отдельной паре прогонов на Intel с обратным порядком запуска `--trim` сократил медиану максимальной памяти удерживаемых процессов между сборками с **570,2 до 301,4 МиБ** по метрике PSS. Чистая сборка заняла 78,26 и 78,24 с соответственно, а четыре правки подорожали с 12,65 до 14,45 с. Пиковая память во время самой компиляции может быть заметно выше. Если постоянно переключаешься между файлами и память есть, можно [удерживать больше процессов](../experiments/pool/#по-русски).

### Что сравнивали

* На **Core i3** работали [файлы из готового deb](intel/results/). На **Ryzen** время измерили у [нативного прототипа](../experiments/angle/results/) с запуском от lab5 и изменённым планированием. В обоих случаях `cc1plus` совпадает побайтно. На Ryzen [отдельно проверили](results/installed.json.gz) команды и результат работы пакета. Полоски для Ryzen относятся к прототипу.
* Взяли [QmlPuppetCommunication](https://github.com/qt-creator/qt-creator/tree/v16.0.1/src/libs/qmlpuppetcommunication) из Qt Creator 16.0.1 и собрали [отдельную цель CMake](../experiments/angle/project.cmake) с Qt 6.8.2, C++20 `-O0 -g`, Ninja `-j2` и mold. У всех четырёх вариантов одинаковые флаги, пути к заголовкам, драйвер и библиотеки. Для контроля собрали обычный модуль C++ GNU GCC 16.2.0 из исходников. PCH, unity и кеш объектов выключены. Файловый кеш ОС мог быть прогрет.
* Для каждого варианта сделали четыре прогона, меняя порядок. Отсчёт начинается после настройки CMake в пустом каталоге сборки. Включены компиляция, создание статической библиотеки и линковка. В одном сеансе по очереди меняли два настоящих метода. Каждая из четырёх правок пересобирала один объект, обновляла библиотеку и заново линковала программу. Её ответ должен был меняться каждый раз. Время проверки файлов и закрытия сеанса в таблицу не входит.
* В обеих версиях lab включён `--overlap`, в lab6 дополнительно `--angles`. Контрольные запуски с `--check` компилируют подходящие файлы повторно. В замерах времени сравнивали байты объектов, зависимости, библиотеки, исполняемые файлы и ответы программы внутри одного каталога сборки. Здесь много одинаковых заголовков. На всей IDE или в проекте с другой структурой эффект может быть другим.

### Что с большой сборкой из 8 691 команды Qt

**В самом Qt правило для угловых скобок не добавило ни одной группы.** Время сборки 48 файлов Qt Creator выше зависит от структуры их заголовков. В [другом проекте, Qt 6.8.2](../results/qt6/#по-русски), планировщику помог флаг `--guards`. Вариант с `--angles` дал те же группы с точностью до каждой команды, как вместе с `--guards`, так и без него.

| Параметры плана | Группы | Команды в группах | Доля прежнего времени компиляций | Возможные повторные использования по модели |
|---|---:|---:|---:|---:|
| По умолчанию | 97 | 1 089 | 10,79% | 498 |
| `--minimum 2` | 213 | 1 321 | 13,98% | 507 |
| `--guards` | 197 | 1 716 | 22,37% | 772 |
| `--guards --minimum 2` | 415 | 2 152 | 29,17% | 810 |

[Восемь планов](results/qt-plans.json) имитируют переход на ig++ по готовой базе команд. Планировщик читает до 8 193 байт начала выбранных исходников и заголовков. Сгенерированные задания QML распознаёт по пути. Проценты показывают долю подходящих файлов в сумме длительностей компиляций из прежнего журнала Ninja с обычным ig++ при `-j10`. Компилятору ещё предстоит проверить каждый запрос, обработать уникальный код и создать объектный файл.

**Почему ещё 436 кандидатов дали в модели только 38 повторных использований.** При снижении порога с `--guards` добавились 218 пар. В 180 из них две компиляции шли одновременно. [Модель](qt_plans.py) сохраняет прежнее расписание, держит в памяти все парсеры и разрешает использовать парсер повторно только после завершения предыдущего задания. В оставшихся 38 парах такая возможность возникает по одному разу. В реальном сеансе расписание может измениться, а парсер может не сохраниться. Рассчитать время сборки или ускорение по этой таблице нельзя. [Проверить свой проект](../../docs/QUICKSTART.md#быстрая-пересборка-с-igcc-lab).

Для повторного анализа исходников добавь к команде `qt_plans.py` ниже флаг `--git PATH` с путём к [семи локальным репозиториям Qt](../review/QT-GROUPS.md). Без этого флага проверяются сохранённые группы и времена.

### Что ещё проверили

В [тесте режимов CMake](results/standards.json.gz) GNU GCC 16.2, ig++ exp2 и lab6 собрали и запустили 32 небольшие программы C++ с библиотекой на Си. Проверили все 28 обозначений стандартов C++ из `c.opt` GCC 16.2, режим по умолчанию, `-ansi`, два конфликтующих флага и длинную запись `--std=c++17`. Для 93 объектов сеанс независимо перепроверил результат ускоренного разбора. Три файла с длинной записью сразу отправились обычному компилятору. Программы, объекты и записанные зависимости совпали. Примеры охватывают выбор режима и отдельные возможности от C++98 до C++26. Для вывода о полном соответствии стандартам этого недостаточно.

На [Intel](intel/results/cases.json.gz) и [Ryzen](../experiments/angle/stress/results/cases.json.gz) проверили по 368 запросов. На каждом процессоре получили 140 успешных компиляций, 16 ожидаемых ошибок с одинаковой диагностикой и 212 случаев, когда экспериментальный режим отказался брать файл в работу. Отказы считаем отдельно. В обычном сеансе такие файлы обрабатывает стандартный компилятор.

### Независимая сборка пакета

На Core i3 [собрали пакет с нуля](results/rebuild.json) из архива исходников без доступа к сети. **Все байты deb для amd64 совпали.** Сверили 83 файла по списку после распаковки, девять изменённых файлов C++, общую контрольную сумму списка из 798 базовых объектных файлов и сам компилятор C++ до и после BOLT. SHA-256 пакета `0619e9e9f3f622963d4af6d12519eceb10b1cc45baed9fc9de39ca61798c3251`. В этом опыте совпадали версии инструментов, профили и пути.

При первой попытке обнаружили расхождение в метаданных пакета. На разных файловых системах одни и те же файлы могут занимать разное число блоков. Для `Installed-Size` [скрипт упаковки](package) теперь округляет размер каждого файла вверх до целого КиБ и добавляет по одному КиБ на каталог. [Проверка](verify_lab.py) охватывает размер и все 34 устанавливаемых файла. После исправления сжатые данные пакета (`data.tar.xz`) остались побайтно прежними.

Для повторения нужна заранее подготовленная доверенная [файловая система Debian](README.md#rebuild-from-source) с igcc exp2 и объединённым `/usr`. Запускай из корня репозитория от обычного пользователя. Понадобятся пространства имён для непривилегированных пользователей и bubblewrap. Если `bwrap` лежит за пределами `/usr/bin`, задай полный путь к нему в переменной `BWRAP`. Положи архив и deb в одну папку. Выбери новые пути для сборки и отчёта.

~~~sh
assets=/path/to/downloads
source="$assets/igcc-lab_0.5.1.lab6_amd64_source.tar.xz"
bash next/angles/isolate /path/to/debian-root "$source" lab6-repeat &&
  python3 -B next/angles/verify_rebuild.py --build lab6-repeat \
    --dist "$assets" --out lab6-repeat.json
~~~

Команды ниже проверят сохранённые результаты из корня репозитория. Новая сборка при этом не запускается.

~~~sh
python3 -B next/angles/verify_lab.py
python3 -B next/angles/verify_compare.py
python3 -B next/angles/qt_plans.py
python3 -B next/angles/verify_standards.py
python3 -B next/angles/verify_rebuild.py
python3 -B next/angles/chart.py --check
~~~
