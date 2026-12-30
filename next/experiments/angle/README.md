# One Qt header, many implementation files

**Reusing the first Qt include cut the median clean build from 28.87 s to 25.47 s and four linked edits from 4.46 s to 3.21 s against lab5 at `-j2`.** This test uses a component of Qt Creator 16.0.1 on a Ryzen 5 3600. It is a particularly good fit for sharing. [По-русски](#по-русски)

![Time by job count for a 48-object Qt Creator component](angle-en.svg)

The teal bars use a modified GCC 16.2.0 C++ frontend with the lab5 launcher and a new eligibility rule. The [packaged version](../../angles/) uses the same native compiler and exposes the rule as `--angles`. Regular `ig++` does not keep these parsers. [Compare the prototype on Ryzen and the final package on Core i3](../../angles/RESULTS.md).

### What changed

Many small classes start their own implementation by including a matching header. Two such headers can both contain these lines before their declarations.

```cpp
#pragma once
#include <QMetaType>
```

[The C++ change](../../../compiler/experimental/angle.h) lets GCC's `libcpp/lex.cc` recognize this exact form, in addition to quoted names. The [planner](angle_build.py) selects candidates with the same directory, flags and header prefix. The compiler still compares all consumed bytes in `libcpp/files.cc` before resuming. The scanner does not resolve header names itself. Macros, parent paths and extra tokens inside the directive are outside this rule.

* In [3,374 recorded commands](results/survey.json), 3,039 were source C++ jobs. The existing quoted-include rule found 658 jobs in groups of at least three. The angle rule found 138 more, plus 70 pairs below the default threshold. This is a source survey, without timing.
* In the 48-object test, 29 jobs went through shared parsers. At `-j2`, 11 started a parser and 18 used one that already existed. The four edits each reused live state. A group can need several starts when builds overlap or slots are evicted.
* At `-j12`, the trial beat a regular `ig++` clean build by about 4%. The much larger gap to GNU includes earlier igcc improvements. The shorter edit time matters most when the session stays open.

### Measurement and checks

[Qt Creator v16.0.1](https://github.com/qt-creator/qt-creator/tree/v16.0.1/src/libs/qmlpuppetcommunication) supplies the sources and Unix file list. [Standalone CMake](project.cmake) builds a static library with Qt 6.8.2, its generated moc unit and a [probe](probe.cpp). We use C++20, `-O0 -g`, Ninja and mold. All variants use the same flags, include paths and libraries. The GNU control uses a stock GCC 16.2.0 frontend built from source. There is no precompiled header, unity build or object cache.

Timing starts after configuration, with an empty output tree per run. It includes compilation, archive and link, and excludes output inspection. The edits alternate between two real source files. Each changes a method, rebuilds one object and relinks. The probe must change its answer after every edit. The four-way order rotates at two and twelve jobs, with a forward and reverse pass at six. The charts show medians within a job count. The separate `--check` runs pay for duplicate compilation. The machine and filesystem may be warm. The same editor layout profile was used on both native builds, with about 1% stale BOLT samples in the changed binary.

The runner checks object bytes, Ninja dependencies, archive, executable and program output within each build path. The [stress set](angle_cases.py) adds 140 successful requests, 16 matching compile errors and 212 safe refusals on unsupported inputs. The [trim test](trim_study.py) at twelve jobs cut median maximum idle PSS from 2,338 to 697 MiB, but four edits took 3.79 s instead of 3.23 s. PSS counts shared pages proportionally, sampled between builds. It misses transient memory peaks.

### Recheck the records

Run these commands in this directory with Python 3.11 or newer. Supply a local Qt Creator v16.0.1 source tarball to `survey.py --archive FILE` and `verify_angle.py --archive FILE` to check the original inputs as well.

```sh
python3 -B test_angle.py
python3 -B test_trim.py
python3 -B test_evidence.py
python3 -B survey.py
python3 -B verify_angle.py
python3 -B verify_scale.py
python3 -B verify_trim.py
python3 -B verify_cases.py
python3 -B chart.py --check
```

## По-русски

**На двух потоках компонент Qt Creator собрался за 25,47 с вместо 28,87 с у lab5. Четыре правки с перелинковкой заняли 3,21 с вместо 4,46 с.** Этот компонент особенно хорошо подходит для повторного использования заголовков. На всём Qt Creator такой выигрыш пока не измерен.

![Сборка 48 объектов и четыре правки при разном числе потоков](angle-ru.svg)

Бирюзовые полоски показывают опыт с изменённым компилятором C++ GCC 16.2.0 и программой запуска от lab5. В [пакете lab6](../../angles/#по-русски) тот же `cc1plus`. Новое правило включается флагом `--angles`. При обычном запуске `ig++` компилятор заканчивает работу после каждого файла. [Сравнение прототипа на Ryzen и готового пакета на Core i3](../../angles/RESULTS.md#по-русски).

### Как работает

Пусть `a.cpp` и `b.cpp` подключают собственные файлы `a.h` и `b.h`. Оба заголовка начинаются с `#pragma once` и строки `#include <QMetaType>`. Компилятор один раз разбирает общий участок. Дальше каждое объявление обрабатывает отдельно.

[Изменение на C++](../../../compiler/experimental/angle.h) добавляет в `libcpp/lex.cc` проверку буквального имени в угловых скобках. Сохраняется поддержка имён в кавычках. [Планировщик](angle_build.py) сверяет каталог, параметры и начало заголовка. Перед продолжением `libcpp/files.cc` сравнивает все использованные байты. Поиск файла остаётся за препроцессором GCC. Макросы, переходы к родительскому каталогу и лишние символы в директиве правило отвергает.

* В [плане Qt Creator](results/survey.json) из 3 374 команд было 3 039 исходных файлов C++. Правило для кавычек нашло 658 файлов в группах от трёх. Угловые скобки добавили 138 файлов. Ещё 70 пар не проходят обычный порог. Эти числа показывают охват исходников.
* Из 48 объектов через новый механизм прошли 29. На двух потоках 11 раз понадобилось создать состояние, 18 раз подошло уже готовое. При всех четырёх правках использовали готовое состояние.
* На двенадцати потоках чистая сборка опередила обычный `ig++` примерно на 4%. Разница с исходным GNU GCC включает всю предыдущую работу над igcc. Самый заметный выигрыш от этой доработки пришёлся на правки в открытой сессии.

### Что именно измеряли

Взяли [QmlPuppetCommunication из Qt Creator 16.0.1](https://github.com/qt-creator/qt-creator/tree/v16.0.1/src/libs/qmlpuppetcommunication) с исходным списком файлов под Unix. [Отдельный проект CMake](project.cmake) собирает статическую библиотеку, код moc и [проверочную программу](probe.cpp). Для всех вариантов одинаковые Qt 6.8.2, заголовки, библиотеки, C++20, `-O0 -g`, Ninja и mold. Контрольный GNU GCC 16.2.0 собран из исходников. PCH, объединение единиц трансляции и кеш объектов выключены.

Отсчёт начинается после настройки CMake при отсутствии готовых объектов. Время включает компиляцию, создание архива и линковку. Проверка результатов идёт отдельно. По очереди меняли методы в двух файлах. После каждой правки должен пересобраться один объект и измениться ответ программы. Для двух и двенадцати потоков меняли порядок четырёх вариантов, для шести прошли его в обе стороны. На графике медианы. Системный файловый кеш мог быть прогрет. Для обеих версий применяли один профиль размещения кода. В изменённой версии BOLT отметил около 1% устаревших образцов.

В пределах каждого пути сборки сверяли содержимое объектов, зависимости Ninja, библиотеку, исполнимый файл и вывод. Проверку `--check` с двойной компиляцией вынесли в отдельные запуски. [Проверка пограничных случаев](angle_cases.py) дала 140 успешных запросов, 16 ожидаемых ошибок с совпадающей диагностикой и 212 отказов от повторного использования.

В [опыте с освобождением памяти](trim_study.py) при `-j12` медиана максимума PSS между сборками упала с 2 338 до 697 МиБ. Четыре правки при этом заняли 3,79 с вместо 3,23 с. PSS делит общие страницы между процессами пропорционально. Кратковременные пики во время компиляции замер не охватывает.

Для перепроверки выполни команды из раздела выше в этой папке. Нужен Python 3.11 или новее. Если есть исходный архив Qt Creator 16.0.1, добавь `--archive ПУТЬ` к `survey.py` и `verify_angle.py`.
