# Qt 6.8.2 · 8,691 C and C++ compilations

**A clean build took 32 min 14 s with igcc and 36 min 14 s with Debian GCC 16.2.0.** The difference on one Ryzen 5 3600 was 239.65 seconds, or 11.0% less elapsed time (1.124×). Both used mold 3.0.0. Neither used precompiled headers, unity builds or an object cache.

[Reproduce the build](REPRODUCE.md) · [Older Intel CPU](intel/) · [Repeated small builds](../) · [По-русски](#по-русски)

![Clean and incremental Qt build times on Ryzen](ryzen/qt-en.svg)

| Operation | Objects / links | Debian GCC 16.2, s | igcc, s | Time saved |
| --- | ---: | ---: | ---: | ---: |
| Clean build | 8,691 / 1,573 | 2173.98 | 1934.33 | 11.0% |
| C++ edit | 1 / 1 | 2.188 | 2.075 | 5.2% |
| QML edit | 2 / 1 | 2.313 | 2.208 | 4.5% |
| Header edit | 10 / 1 | 3.396 | 3.316 | 2.4% |

The [edit benchmark](ryzen/edits.json) alternates the compiler order and records elapsed time up to the end of the Ninja build. Times are medians of four pairs per change. Every round changes the application name in `gallery.cpp`, a width in `gallery.qml` and a `Q_CLASSINFO` value in `contactmodel.h`. Each change is built separately. These edits affect small examples. A header imported throughout the application can trigger much more work. The [smaller benchmark](../) includes a header shared by all translation units.

## What was timed

- Debian 13 amd64, Ryzen 5 3600, 6 cores and 12 threads. Ninja `-j10 all`, Debug with no `-g` in the base Debug flags. Qt selected `-Og` on 8,686 GNU commands, `-O0` on four and `-O3` on one.
- Seven Qt modules including Qt Base and Qt Declarative. There were 8,577 C++ and 114 C objects, 1,573 link steps, code generators, tests and examples. The timer includes building the tests. Configuration and running the tests were separate.
- [igcc 0.5.0~exp1](ryzen/real-igcc-summary.json) ran first, followed by [Debian GCC 16.2.0](ryzen/real-gcc-summary.json). Fresh build directories and one source tree. The filesystem cache was not flushed. This single pair cannot estimate run-to-run variation.
- Both compilers failed to build the bundled glslang with the original `SpvBuilder.h`. The [preparation step](../../tools/qt_build.py) checks the file hash and adds one `#include <cstdint>` for both. This is a modified source tree.
- The two GNU builds used the same libstdc++ runtime and normalized commands. The Debian and igcc toolchains supply their own headers. The comparison covers both packages as installed.


## Where the time went

The [Ninja intervals](ryzen/intervals.json.gz) show **5,619 of 8,691** object jobs finishing in less time with igcc. The 100 longest jobs from the Debian run totaled 1,451.59 seconds on Debian and 1,234.07 on igcc. Jobs run concurrently, so their sum is different from elapsed time. GNU time recorded 22,132.22 and 19,743.25 CPU seconds respectively. Peak RSS reported by GNU time was 1,801.7 and 1,825.8 MiB, respectively. This excludes the sum across concurrent processes.

**Qt SVG was an exception.** Across 41 object jobs the sum of overlapping intervals increased from 86.550 to 118.605 seconds. Several igcc jobs took unusually long. [Replaying those 41 commands](ryzen/svg.json) in isolation with ten workers, alternating the order across four pairs, gave median elapsed times of 7.963 seconds for GCC and 6.908 for igcc. All 328 recompiled objects matched the respective compiler’s original outputs byte for byte. This rerun excludes linking and generators. It did not reproduce the slowdown or identify its cause.

## What was checked

- [Compiler warnings](ryzen/warnings.json) matched as a multiset after normalizing paths. Both GNU builds printed 10,758 warning lines, including 10,677 for `-Wsfinae-incomplete=`. This includes repeated warnings.
- All [24 selected CTest programs](ryzen/ctest.json) passed for each GNU build, including threading, QML and Qt Quick tests. This is a subset of the Qt suite.
- [All 7,258 QtCore exports](ryzen/real-core.json) matched by symbol, version, binding, visibility, kind and data size. Addresses and function lengths were omitted. No complete object files matched the Debian build byte for byte. After processing with `objcopy --remove-section=.comment`, 5,678 matched. Another 2,595 had equal `objdump -drw` output. For 418 objects the listings differed.
- To check those differences, [the replay](../../tests/qt_reference.py) replaces `cc1` and `cc1plus` with unchanged GNU 16.2 programs under igcc’s headers and flags.

These checks cover the recorded configuration. They cannot establish full ABI compatibility or rule out every miscompilation. See [the scripts and saved evidence](../../tests/).

## По-русски

**Сборка с нуля заняла 32 мин 14 с на igcc и 36 мин 14 с на Debian GCC 16.2.0.** На этом Ryzen 5 3600 сэкономили 239,65 с, или 11,0% времени. Ускорение составило 1,124×. В обеих сборках использовали mold 3.0.0. PCH, объединение файлов и кеш объектных файлов отключили.

[Повторить замер](REPRODUCE.md) · [Старый Intel](intel/) · [Повторные малые сборки](../)

![Время чистой сборки и пересборок Qt на Ryzen](ryzen/qt-ru.svg)

| Сценарий | Объекты / линковки | Debian GCC 16.2, с | igcc, с | Экономия времени |
| --- | ---: | ---: | ---: | ---: |
| С нуля | 8 691 / 1 573 | 2173,98 | 1934,33 | 11,0% |
| Правка C++ | 1 / 1 | 2,188 | 2,075 | 5,2% |
| Правка QML | 2 / 1 | 2,313 | 2,208 | 4,5% |
| Правка заголовка | 10 / 1 | 3,396 | 3,316 | 2,4% |

[Для каждой правки](ryzen/edits.json) приведена медиана четырёх пар запусков с чередованием порядка компиляторов. Время отсчитывали до завершения Ninja. В каждом раунде меняли имя приложения в `gallery.cpp`, ширину в `gallery.qml` и метаданные `Q_CLASSINFO` в `contactmodel.h`. После каждого изменения запускали сборку. Это небольшие примеры внутри большого проекта. Изменение заголовка, от которого зависят тысячи файлов, может вызвать гораздо больше работы. В [малом тесте](../) есть отдельная правка общего заголовка для всех файлов.

### Условия

- Debian 13 amd64, Ryzen 5 3600, 6 ядер и 12 потоков. Ninja `-j10 all`, Debug без `-g` в базовых флагах. Для GNU сама Qt выбрала `-Og` в 8 686 командах, `-O0` в четырёх и `-O3` в одной.
- Семь модулей Qt, среди них Qt Base и Qt Declarative. Собрано 8 577 объектов C++ и 114 объектов C. Выполнено 1 573 шага линковки. Во время замера работали генераторы кода, собирались тесты и примеры. Настройку CMake и запуск тестов считали отдельно.
- Первым шёл [igcc 0.5.0~exp1](ryzen/real-igcc-summary.json), вторым [Debian GCC 16.2.0](ryzen/real-gcc-summary.json). Исходники общие, каталоги сборки свежие. Файловый кеш ОС не сбрасывали. По одной паре нельзя оценить разброс времени.
- Обе сборки падали в `SpvBuilder.h` из glslang. При [подготовке исходников](../../tools/qt_build.py) проверили хеш файла и добавили для обоих компиляторов одну строку `#include <cstdint>`.
- У GNU совпали команды после замены путей и исполняемых файлов, а также версия загружаемой libstdc++. У каждого комплекта свои заголовочные файлы. Это сравнение установленных комплектов целиком.


### На что ушло время

По [интервалам Ninja](ryzen/intervals.json.gz) igcc быстрее собрал **5 619 из 8 691** объектов. Для сотни самых долгих задач Debian сумма интервалов составила 1 451,59 с на Debian и 1 234,07 с на igcc. Задачи идут параллельно, поэтому складывать эти числа со временем всей сборки нельзя. GNU time показал 22 132,22 и 19 743,25 с процессорного времени. Пик памяти по GNU time составил 1 801,7 и 1 825,8 МиБ соответственно. Это пик отдельного процесса. Суммарное потребление одновременных процессов здесь не измерено.

**В Qt SVG получилось иначе.** Для 41 объекта сумма перекрывающихся интервалов выросла с 86,550 до 118,605 с. Несколько задач igcc выполнялись необычно долго. [Повторили те же 41 команду](ryzen/svg.json) отдельно, в десять потоков, меняя порядок компиляторов. Медианы четырёх пар составили 7,963 с для GCC и 6,908 с для igcc. Все 328 повторно собранных объектов побайтно совпали с результатами исходной сборки тем же компилятором. В повторе нет генераторов и линковки. Причина исходного замедления остаётся неизвестной.

### Что сверили

- [Предупреждения](ryzen/warnings.json) совпали после нормализации путей с учётом числа повторов. Обе сборки GNU вывели 10 758 строк предупреждений. Из них 10 677 относятся к `-Wsfinae-incomplete=`.
- В обеих сборках GNU прошли [24 выбранные программы CTest](ryzen/ctest.json), включая проверки потоков, QML и Qt Quick. Это часть набора тестов Qt.
- [Все 7 258 экспортируемых символов QtCore](ryzen/real-core.json) совпали по имени, версии, типу, связыванию, видимости и размеру данных. Адреса и длины функций не сравнивали. Исходные объекты Debian и igcc побайтно различались все. После `objcopy --remove-section=.comment` совпали 5 678 объектов. Ещё у 2 595 совпал вывод `objdump -drw`. У 418 объектов он различался.
- Для проверки этих различий [повторная сборка](../../tests/qt_reference.py) подставляет неизменённые `cc1` и `cc1plus` GNU 16.2 при заголовках и параметрах igcc.

Эти проверки относятся к конкретной конфигурации. Они не доказывают полную совместимость ABI и не исключают все ошибки генерации кода. [Инструкции и проверки](../../tests/).
