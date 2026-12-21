# Qt 6.8.2 · 8,691 C and C++ compilations

**The clean build took 31 min 54 s with igcc and 36 min 14 s with Debian GCC 16.2.0.** On a Ryzen 5 3600 this saved 260.20 seconds or 12.0% of the elapsed time (1.136×). Both used mold 3.0.0 with precompiled headers, unity builds and object caches disabled.

[Reproduce the build](REPRODUCE.md) · [Older Intel CPU](intel/) · [Repeated small builds](../) · [По-русски](#по-русски)

![Clean and incremental Qt build times on Ryzen](ryzen/qt-en.svg)

| Operation | Objects / links | Debian GCC 16.2, s | igcc, s | Time saved |
| --- | ---: | ---: | ---: | ---: |
| Clean build | 8,691 / 1,573 | 2173.98 | 1913.78 | 12.0% |
| C++ edit | 1 / 1 | 2.194 | 2.058 | 6.2% |
| QML edit | 2 / 1 | 2.319 | 2.199 | 5.2% |
| Header edit | 10 / 1 | 3.521 | 3.277 | 6.9% |

The [edit benchmark](ryzen/edits.json) alternates the compiler order and records elapsed time up to the end of the Ninja build. Times are medians of four pairs per change. Every round changes the application name in `gallery.cpp`, a width in `gallery.qml` and a `Q_CLASSINFO` value in `contactmodel.h`. Each change is built separately. These edits affect small examples. A header imported throughout the application can trigger much more work. The [smaller benchmark](../) includes a header shared by all translation units.

## What was timed

- Debian 13 amd64, Ryzen 5 3600, 6 cores and 12 threads. Ninja `-j10 all`, Debug with no `-g` in the base Debug flags. Qt selected `-Og` on 8,686 GNU commands, `-O0` on four and `-O3` on one.
- Seven Qt modules including Qt Base and Qt Declarative. There were 8,577 C++ and 114 C objects, 1,573 link steps, code generators, tests and examples. The timer includes building the tests. Configuration and running the tests were separate.
- [Debian GCC 16.2.0](ryzen/real-gcc-summary.json) was measured first. [igcc 0.5.0~exp2](ryzen/real-igcc-summary.json) was rebuilt after fixing C++ exception handling, reusing the Debian control. Fresh build directories and one source tree. The filesystem cache was not flushed. This single pair cannot estimate run-to-run variation.
- Both compilers failed to build the bundled glslang with the original `SpvBuilder.h`. The [preparation step](../../tools/qt_build.py) checks the file hash and adds one `#include <cstdint>` for both. This is a modified source tree.
- The two GNU builds used the same libstdc++ runtime and normalized commands. The Debian and igcc toolchains supply their own headers. The comparison covers both packages as installed.


## Where the time went

The [Ninja intervals](ryzen/intervals.json.gz) show shorter times for **5,683 of 8,691** objects. The 100 longest jobs from the Debian run totaled 1,451.59 s on Debian and 1,135.55 s on igcc. These intervals overlap. GNU time reported 22,132.22 and 19,556.42 CPU seconds, respectively. Peak RSS was 1,801.7 and 1,820.9 MiB per process. This excludes the combined memory use of parallel jobs.

[Qt SVG replay](ryzen/svg.json) repeated the same 41 object jobs in isolation with ten workers and alternating order. Medians of four runs were 8.166 s for GCC and 6.786 s for igcc. All 328 objects matched their original compiler outputs byte for byte. This excludes linking and generators.

## What was checked

- [Compiler warnings](ryzen/warnings.json) matched as a multiset after normalizing paths. Both GNU builds printed 10,758 warning lines, including 10,677 for `-Wsfinae-incomplete=`. This includes repeated warnings.
- All [24 selected CTest programs](ryzen/ctest.json) passed for each GNU build, including threading, QML and Qt Quick tests. This is a subset of the Qt suite.
- [All 7,258 QtCore exports](ryzen/real-core.json) matched by symbol, version, binding, visibility, kind and data size. Addresses and function lengths were omitted. No complete object files matched the Debian build byte for byte. After processing with `objcopy --remove-section=.comment`, 5,679 matched. Another 2,595 had equal `objdump -drw` output. For 417 objects the listings differed.
- [Independent replay](ryzen/differences.json) replaced the optimized C and C++ front ends with the original GNU 16.2 programs, preserving the driver, include paths and options. All **417 of 417** objects matched the igcc outputs byte for byte. This narrows what caused the difference with Debian. It does not establish a complete cause or prove equivalence for other inputs.

These checks cover the recorded configuration. They cannot establish full ABI compatibility or rule out every miscompilation. See [the scripts and saved evidence](../../tests/).

## По-русски

**Сборка с нуля заняла 31 мин 54 с на igcc и 36 мин 14 с на Debian GCC 16.2.0.** На Ryzen 5 3600 сэкономили 260,20 с, или 12,0% времени. Ускорение составило 1,136×. В обеих сборках использовали mold 3.0.0. Предкомпилированные заголовки, объединение исходников и кеш объектов отключили.

[Повторить замер](REPRODUCE.md) · [Старый Intel](intel/) · [Повторные малые сборки](../)

![Время чистой сборки и пересборок Qt на Ryzen](ryzen/qt-ru.svg)

| Сценарий | Объекты / линковки | Debian GCC 16.2, с | igcc, с | Экономия времени |
| --- | ---: | ---: | ---: | ---: |
| С нуля | 8 691 / 1 573 | 2173,98 | 1913,78 | 12,0% |
| Правка C++ | 1 / 1 | 2,194 | 2,058 | 6,2% |
| Правка QML | 2 / 1 | 2,319 | 2,199 | 5,2% |
| Правка заголовка | 10 / 1 | 3,521 | 3,277 | 6,9% |

[Для каждой правки](ryzen/edits.json) приведена медиана четырёх пар запусков с чередованием порядка компиляторов. Время отсчитывали до завершения Ninja. В каждом раунде меняли имя приложения в `gallery.cpp`, ширину в `gallery.qml` и метаданные `Q_CLASSINFO` в `contactmodel.h`. После каждого изменения запускали сборку. Это небольшие примеры внутри большого проекта. Изменение заголовка, от которого зависят тысячи файлов, может вызвать гораздо больше работы. В [малом тесте](../) есть отдельная правка общего заголовка для всех файлов.

### Условия

- Debian 13 amd64, Ryzen 5 3600, 6 ядер и 12 потоков. Ninja `-j10 all`, Debug без `-g` в базовых флагах. Для GNU сама Qt выбрала `-Og` в 8 686 командах, `-O0` в четырёх и `-O3` в одной.
- Семь модулей Qt, среди них Qt Base и Qt Declarative. Собрано 8 577 объектов C++ и 114 объектов C. Выполнено 1 573 шага линковки. Во время замера работали генераторы кода, собирались тесты и примеры. Настройку CMake и запуск тестов считали отдельно.
- Сначала измерили [Debian GCC 16.2.0](ryzen/real-gcc-summary.json). После исправления обработки исключений C++ пересобрали Qt с [igcc 0.5.0~exp2](ryzen/real-igcc-summary.json) и сравнили с тем же контрольным запуском Debian. Исходники общие, каталоги сборки свежие. Файловый кеш ОС не сбрасывали. По одной паре нельзя оценить разброс времени.
- Обе сборки падали в `SpvBuilder.h` из glslang. При [подготовке исходников](../../tools/qt_build.py) проверили хеш файла и добавили для обоих компиляторов одну строку `#include <cstdint>`.
- У GNU совпали команды после замены путей и исполняемых файлов, а также версия загружаемой libstdc++. У каждого комплекта свои заголовочные файлы. Это сравнение установленных комплектов целиком.


### На что ушло время

По [интервалам Ninja](ryzen/intervals.json.gz) igcc быстрее собрал **5 683 из 8 691** объектов. Для сотни самых долгих задач Debian сумма интервалов составила 1 451,59 с на Debian и 1 135,55 с на igcc. Интервалы перекрываются. GNU time показал 22 132,22 и 19 556,42 с процессорного времени. Пик памяти отдельного процесса составил 1 801,7 и 1 820,9 МиБ. Суммарное потребление одновременных процессов здесь не измерено.

[Отдельно пересобрали Qt SVG](ryzen/svg.json). По четыре раза на каждый компилятор в чередующемся порядке, по 41 объекту в десять потоков. Медианы составили 8,166 с у GCC и 6,786 с у igcc. Все 328 объектов побайтно совпали с соответствующими результатами полной сборки. Линковка и генераторы сюда не входят.

### Что сверили

- [Предупреждения](ryzen/warnings.json) совпали после нормализации путей с учётом числа повторов. Обе сборки GNU вывели 10 758 строк предупреждений. Из них 10 677 относятся к `-Wsfinae-incomplete=`.
- В обеих сборках GNU прошли [24 выбранные программы CTest](ryzen/ctest.json), включая проверки потоков, QML и Qt Quick. Это часть набора тестов Qt.
- [Все 7 258 экспортируемых символов QtCore](ryzen/real-core.json) совпали по имени, версии, типу, связыванию, видимости и размеру данных. Адреса и длины функций не сравнивали. Исходные объекты Debian и igcc побайтно различались все. После `objcopy --remove-section=.comment` совпали 5 679 объектов. Ещё у 2 595 совпал вывод `objdump -drw`. У 417 объектов он различался.
- [Повторная проверка](ryzen/differences.json) с исходными программами GNU 16.2 на тех же заголовках и с теми же флагами дала **417 из 417** побайтовых совпадений с igcc. Эта проверка сужает круг возможных причин расхождения с Debian. Точную причину она не устанавливает.

Эти проверки относятся к конкретной конфигурации. Они не доказывают полную совместимость ABI и не исключают все ошибки генерации кода. [Инструкции и проверки](../../tests/).
