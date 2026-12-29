# What changed in igcc-lab lab5?

**On a Qt Quick application, the packaged command beat both GNU GCC 16.2 and ig++ exp2 in all six clean builds and 24 edits.** The test repeats four distinct edits. [Install on Debian 13 amd64](README.md) · [Estimate coverage on your project](COVERAGE.md) · [По-русски](#по-русски)

## A linked application with nested QML

![Qt Quick clean build and four edits, including generation and linking](qml-en.svg)

We put [twelve Qt Quick Controls](../experiments/qmlpaths/) in `views/blocks`, built 19 objects and ran the application after each step. Each edit to Action or Button triggered two compilations and a link. Lab5 automatically handled twelve generated files in the first build and one of the two compilations on each edit. We used `igcc-lab edit` with its default sharing settings. No `--guards`, `--keep` or `--overlap` was needed.

| Six balanced rounds | Clean | Four edits together | Total incl. close |
|---|---:|---:|---:|
| GNU GCC 16.2 | 12.431 s | 6.627 s | 19.054 s |
| ig++ exp2 | 8.614 s | 4.573 s | 13.185 s |
| lab5 | 5.513 s | 2.097 s | 7.645 s |

For the six complete sessions the paired speedup over GNU GCC ranged from **2.46× to 2.52×**. For the four-edit sequence alone the range was **3.10× to 3.19×**. Against ordinary ig++ it was **2.15× to 2.20×** for those edits. A [separate run with independent verification](qml/results/verify.json.gz) took 18.25 s including the clean build. [Six rotations](qml/results/release.json.gz) · [Check the measurements](verify_qml_package.py)

## Qt Quick Templates with C++ header guards

![Qt Quick Templates clean static archive and six C++ edits](templates-en.svg)

[BusyIndicator and ProgressBar](../experiments/guarded/) use distinct private headers. A matching first include is an opportunity to share work. Lab5 with `--guards` accepted all 12 initial commands on this selection. Lab4 compiled the 12 individually. Both used `--overlap`. Each of the six edits rebuilt exactly one object and the static archive.

| Four balanced rounds | Clean | Six edits together | Total incl. close |
|---|---:|---:|---:|
| GNU GCC 16.2 | 35.129 s | 34.956 s | 70.168 s |
| ig++ exp2 | 24.700 s | 25.013 s | 49.745 s |
| lab4 | 25.024 s | 16.257 s | 41.446 s |
| lab5 with `--guards` | 20.701 s | 14.180 s | 34.914 s |

The new version beat both GNU and regular ig++ on all four clean builds and all 24 edits. Against lab4 the entire sequence was faster in each round, while **only 14 of the 24 individual edits improved**. Most of the saving came on the first change to each file. BusyIndicator went from 4.48 to 3.39 s and ProgressBar from 4.48 to 3.40 s by median. The [checked run](results/templates-checked.json.gz) with independent compilations took 81.30 s including shutdown. [Four rotations](results/templates-balanced.json.gz) · [Measurement code](time_headers.py)

## How repeatable was the improvement?

**All 10 clean builds and 48 edits finished faster than their paired GNU GCC and ig++ exp2 runs.** There were ten distinct edits, repeated in balanced order. We divided the other compiler's time by lab5's time for the same task and round. The ranges below are the observed minimum and maximum. A value below 1× means lab5 ran slower.

| Case | Compared with | Clean | Edits per round | One edit | Edit wins |
|---|---|---:|---:|---:|---:|
| QML | GCC 16.2 | 2.229–2.284× | 3.104–3.191× | 2.669–3.951× | 24/24 |
| QML | ig++ exp2 | 1.553–1.577× | 2.147–2.195× | 1.873–2.704× | 24/24 |
| C++ | GCC 16.2 | 1.690–1.779× | 2.418–2.500× | 1.693–3.277× | 24/24 |
| C++ | ig++ exp2 | 1.122–1.204× | 1.709–1.788× | 1.155–2.337× | 24/24 |
| C++ | lab4 | 1.133–1.226× | 1.094–1.165× | 0.932–1.379× | 14/24 |

Each edit column excludes the initial build and closing the session. The first C++ edit in each file consistently improved against lab4. Later edits sometimes took longer. [Recompute these ranges](consistency.py).

## What we verified

* [Rebuilding from the published source archive](results/rebuild.json) in a fresh tree with the same tools and build paths reproduced all 798 native object files, all six stages of `cc1plus` and the Debian package byte for byte. An earlier attempt differed in the final ELF metadata. BOLT records the profile path, so the recipe now uses the same path in both builds. [BOLT reported](results/layout.txt) that 1.0% of profile samples belong to functions with a potentially stale profile. This concerns the layout optimization of the compiler executable.
* [The C++ sources in this checkout](../../compiler/) match all 16 corresponding inputs of both staged builds, including the two versions of `libcpp/lex.cc`.

* [Installed-package tests](compat/results/) exercised 28 C++ dialect spellings, including 62 edits checked by independent compilation and two forwarded commands. We also checked 252 debug locations, 24 diagnostics and recovery from eight source errors. Five injected failures included two explicit mismatches. Both were detected. These trials cover selected cases from a much wider language and toolchain.

* The QML run used the actual CLI from the extracted Debian package. The C++ archive used a private staging tree. The compiler, launcher and runtime files in that tree match the package byte for byte. These are separate tests.
* Every step checks all of the objects and the linked application or archive against an ordinary build in the same path. The QML test also checks generated sources, dependencies and the application's resource and component checks. The archive test has no executable link.
* [Eight sets of C++ options](mixed_cases.py) from C++98 to C++26 exercised a 13-file program through 320 launches. With a single leading include and no second stopping point, the earlier editor sometimes discarded the first parse. [The fix](verify_boundary.py) avoided 42 ordinary recompilations in the guarded trial across seven configurations. A real refusal at a later boundary still falls back. A separate [redirect test](change_paths.py) checked 48 launches with a changed include path, header content and guard macro.
* [The optional retained parser](../experiments/keep/) can help the first edit of a selected individual file. Its memory cost and first-build tradeoff were measured separately. Neither performance chart uses that feature.

## Scope

Qt 6.8.2, CMake, Ninja `-j2`, `-O0 -g`, Ryzen 5 3600, two CPU threads, one Debian host, with mold for executable links. No PCH, unity build or object cache. The GNU control uses the GNU 16.2 C++ compiler with matching headers, driver and libraries. We rotated the order and report separate column medians. Totals include closing the session. Configuration, test execution and idle time between edits are outside the clock.

The [8,691-command clean build](../results/qt6/) used regular igcc exp2 against Debian GCC 16.2. Its saving was 12.0% on this machine. For lab5 we only ran the [planner on that database](COVERAGE.md). Its 1,716 candidates describe possible reuse. Results from the small tests cannot predict a large project's elapsed time.

## По-русски

**В тесте приложения с QML пакет lab5 выиграл у GCC 16.2 и обычного ig++ exp2 все шесть сборок с нуля и 24 пересборки.** Правок было четыре, каждую повторили шесть раз. [Установка](README.md#по-русски) · [Как оценить свой проект](COVERAGE.md#по-русски)

### Приложение Qt Quick с вложенными папками

![Сборка Qt Quick с генерацией файлов и линковкой](qml-ru.svg)

Собирали 12 компонентов Qt Quick Controls из `views/blocks`, всего 19 объектов. Меняли Action и Button. После каждой правки компилировались два файла и заново собиралось приложение. Новая версия автоматически узнала вложенные каталоги. Использовали обычную команду `igcc-lab edit` без дополнительных флагов ускорения.

Медиана полного времени с закрытием сессии составила **19,05 с** у GNU GCC 16.2, **13,18 с** у обычного ig++ exp2 и **7,65 с** у lab5. В шести повторах ускорение серии правок относительно GNU GCC было от 3,10 до 3,19 раза. Относительно ig++ от 2,15 до 2,20 раза. Отдельный прогон lab5 с независимой перепроверкой `--check` занял 18,25 с вместе с чистой сборкой.

### Библиотека Qt Quick Templates

![Сборка статической библиотеки и шесть правок C++](templates-ru.svg)

В исходниках BusyIndicator и ProgressBar разные приватные заголовки, но один и тот же первый подключаемый файл внутри. С `--guards` удалось использовать совместный разбор для всех 12 файлов. В lab4 на первой сборке каждый из них компилировался отдельно. В обоих режимах был включён `--overlap`.

Время сборки и правок с закрытием сессии сократилось с 41,45 с в lab4 до 34,91 с в lab5. Полная серия была быстрее во всех четырёх повторах. Отдельные правки выиграли у GCC и обычного ig++ во всех 24 парах, а у lab4 **в 14 из 24**. Основная экономия пришлась на первое изменение каждого файла. У BusyIndicator оно заняло 3,39 с вместо 4,48 с, у ProgressBar 3,40 с вместо 4,48 с. После каждой из шести правок менялись только один объект и статическая библиотека. Линковки исполняемой программы в этом опыте нет.

### Повторяемость

**Во всех 10 сборках с нуля и 48 пересборках lab5 оказался быстрее GCC и обычного ig++ exp2.** Всего было десять разных правок. Каждую повторили несколько раз, меняя порядок запуска компиляторов. Внутри каждого круга делили время другого компилятора на время lab5 для того же действия. В таблице показаны минимум и максимум. При значении ниже 1× lab5 работал медленнее.

| Задача | С чем сравнили | С нуля | Все правки за круг | Отдельная правка | Выиграно правок |
|---|---|---:|---:|---:|---:|
| QML | GCC 16.2 | 2,229–2,284× | 3,104–3,191× | 2,669–3,951× | 24/24 |
| QML | ig++ exp2 | 1,553–1,577× | 2,147–2,195× | 1,873–2,704× | 24/24 |
| C++ | GCC 16.2 | 1,690–1,779× | 2,418–2,500× | 1,693–3,277× | 24/24 |
| C++ | ig++ exp2 | 1,122–1,204× | 1,709–1,788× | 1,155–2,337× | 24/24 |
| C++ | lab4 | 1,133–1,226× | 1,094–1,165× | 0,932–1,379× | 14/24 |

В расчёт времени правок не входят сборка с нуля и закрытие сессии. У C++ первая правка в каждом файле стабильно выигрывала у lab4. На последующих изменениях иногда получалось медленнее. [Как пересчитать таблицу](consistency.py).

### Насколько можно доверять результату

[Повторная сборка из архива](results/rebuild.json) в пустом каталоге с теми же инструментами и путями дала побайтовое совпадение 798 объектных файлов, всех шести сборок `cc1plus` и пакета Debian. В первой попытке отличалась служебная запись ELF. BOLT сохраняет путь к профилю, поэтому в рецепте теперь задан тот же путь. По [предупреждению BOLT](results/layout.txt) 1,0% замеров профиля приходится на функции, профиль которых мог устареть. Это влияет на выбор расположения машинного кода самого компилятора.

[Все 16 файлов C++ в репозитории](../../compiler/#по-русски) совпали с исходниками обеих сборок, включая две версии `libcpp/lex.cc`.

В [тестах готового пакета](compat/results/) использовали 28 вариантов написания стандартов C++. Для 62 правок запустили независимую компиляцию, ещё два вызова передали обычному компилятору. Проверили 252 позиции в отладочной информации, 24 сообщения диагностики и восстановление после восьми ошибок в коде. Из пяти специально вызванных сбоев два имитировали расхождение результатов. Оба обнаружены. Полный набор тестов GNU в эту проверку не входил.

Для QML запустили команду из готового пакета. Для библиотеки использовали тестовый каталог, у которого `cc1plus`, лаунчер и служебные файлы компилятора побайтово совпадают с содержимым пакета. После каждого шага сверяли объекты и конечный файл с обычной сборкой в тех же каталогах. Приложение QML запускали и проверяли содержимое ресурсов и загрузку изменённых компонентов.

На программе из 13 файлов отдельно проверили восемь наборов параметров C++ от C++98 до C++26. Все 320 запусков дали ожидаемый ответ. Если за первым подключением сразу шёл код, прежний вариант пытался сохранить ещё одну позицию и при отказе начинал заново. Теперь он продолжает с первой позиции. Это [убрало 42 лишние компиляции](verify_boundary.py) в серии с `--guards`. Переключение ссылки на заголовок, изменение его текста и макроса проверили ещё на 48 запусках.

Все замеры на одном Ryzen 5 3600 в Debian с Qt 6.8.2, Ninja `-j2`, `-O0 -g`, без PCH, unity-сборки и кеша объектов. Для линковки приложения использовали mold. Базовый GNU GCC 16.2 работал с теми же драйвером, заголовками и библиотеками. Медианы считали отдельно для каждого столбца после чередования порядка запусков. Настройка CMake, запуск тестов и ожидание следующей правки в замер не входят.

[Большой проект на 8 691 команду](../results/qt6/#по-русски) раньше собирали обычным igcc exp2. Там экономия относительно Debian GCC 16.2 составила 12,0%. У lab5 на тех же данных пока измерили [охват планировщика](COVERAGE.md#по-русски). Переносить цифры маленьких тестов на весь проект ещё рано.

### Проверка сохранённых данных

~~~sh
python3 -B next/headers/verify_headers.py
python3 -B next/headers/verify_boundary.py
python3 -B next/headers/verify_qml_package.py
python3 -B next/headers/verify_package.py
python3 -B next/headers/plot.py --check
python3 -B next/headers/consistency.py --check
~~~
