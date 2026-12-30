# Keep more C++ parsers between builds

**Four files, two jobs, 12 linked edits in 13.95 s instead of 21.44 s.** Two extra idle slots saved 7.49 s when switching files every time. The same setting barely helped when making three edits to one file before moving on. [По-русски](#по-русски)

![Clean sdktool builds and twelve linked changes](pool-en.svg)

Try `igcc-lab edit BUILD -j2 --overlap --extra-parsers 2` with [lab6](../../angles/). Start with `--check` on a trusted test build. The numbers here come from [the original lab5 extension](pool.py), whose slot policy is included in lab6. The earlier standalone [package recipe](USAGE.md) is for reproducing this experiment with lab5.

### Switching between files

A parser holds state for a source or a group of sources. With only two slots, compiling C after A and B can evict A. We allocate the extra slots after the first build. The limit on concurrent build jobs stays at two. The prototype also keeps the limit on opening new single-file parsers per build.

| Qt Creator 16.0.1 sdktool, median | lab5 | Two more slots |
|---|---:|---:|
| Clean build, 25 objects | 11.572 s | 11.579 s |
| ABCD three times | 21.438 s | 13.949 s |
| Edits that used an existing parser | 0/12 | 8/12 |
| Maximum idle PSS, rotating edits | 596.5 MiB | 1,149.5 MiB |
| AAABBBCCCDDD | 13.937 s | 13.925 s |

The four files were `main.cpp`, `operation.cpp`, `settings.cpp` and `sdkpersistentsettings.cpp`. Each input changed the executable. We measured the build with archive and link, excluding verification. The chart includes two runs per control, reversing the order of GNU GCC 16.2.0 and ig++ exp2 in the second pass. The lab5 comparison uses four orders with and without a grouping threshold of two. Lowering that threshold alone did little here. The same-file control uses two runs per configuration.

All runs use a Ryzen 5 3600, Debian 13, Ninja, `-O0 -g`, no precompiled headers, unity or object cache. PSS is sampled between builds and accounts for shared pages. It does not bound peak system memory. Object, dependency, archive and executable checks run within the same temporary path. Separate `--check` runs repeat the successful requests through ordinary compilation.

### Should two files form a group?

![Clean static library and two edits to Qt Quick](two-en.svg)

A [static survey](pairs.py) of 8,691 Qt 6.8.2 commands raised eligible files from 1,716 to 2,152 with `--guards --minimum 2`. Of 218 added pairs, 180 overlapped in the recorded ten-job build. The share of summed task time rose from 22.36% to 29.17%. Scheduling and parallel work prevent turning that percentage directly into a speedup.

We compiled Qt Quick's BusyIndicator and ProgressBar C++ sources, changing the compile pool depth in Ninja while keeping `-j2`. One expression in each file changed. Each measurement includes the static archive. There is no executable in this second test.

* **Serial** builds fell from 7.451 s to 6.923 s. The second source used the state prepared for the first one in all four rounds.
* **Concurrent** builds grew from 4.068 s to 4.494 s. Both parsers had to start. The edits then improved from 7.987 s to 5.804 s with more retained memory. Keep the default threshold of three for an unfamiliar project.

### Recompute

Run in this directory. [The linked test](time_pool.py) uses the Qt Creator v16.0.1 tarball. [The two-file test](time_pair.py) uses the pinned Qt 6.8.2 sources and private headers. Add `--archive FILE` to `verify_pool.py` to compare the original source bytes and `--git DIR` to `pairs.py` for the original Git trees.

~~~sh
python3 -B test_pool.py
python3 -B test_reports.py
python3 -B verify_pool.py
python3 -B verify_pair.py
python3 -B verify_deb.py
python3 -B pairs.py
python3 -B chart.py --check
~~~

## По-русски

**Четыре файла, два потока и 12 правок с линковкой за 13,95 с вместо 21,44 с.** Два дополнительных места для хранения разобранных файлов сэкономили 7,49 с. Выигрыш зависел от того, в каком порядке мы меняли код.

![Сборка sdktool и двенадцать правок с линковкой](pool-ru.svg)

В [lab6](../../angles/#по-русски) попробуй `igcc-lab edit BUILD -j2 --overlap --extra-parsers 2`. Первую проверку на своём проекте проведи с `--check`. Эти цифры получены на [прототипе для lab5](pool.py). В lab6 вошла та же логика. [Отдельный пакет](USAGE.md#по-русски) нужен только для повторения опыта с lab5.

### Переключение между файлами

В двух местах памяти помещаются разборы файлов A и B. Когда приходит C, приходится освободить одно из мест. Если вскоре вернуться к A, его разбор может понадобиться заново. В опыте после первой сборки добавили два места. Число одновременных заданий и ограничение на подготовку новых индивидуальных разборов за одну сборку остались прежними.

| Медианы по sdktool из Qt Creator 16.0.1 | lab5 | Ещё два места |
|---|---:|---:|
| С нуля, 25 объектов | 11,572 с | 11,579 с |
| Три раза по кругу ABCD | 21,438 с | 13,949 с |
| Сколько раз пригодился готовый разбор | 0 из 12 | 8 из 12 |
| Максимальный PSS между сборками по кругу | 596,5 МиБ | 1 149,5 МиБ |
| В порядке AAABBBCCCDDD | 13,937 с | 13,925 с |

Меняли `main.cpp`, `operation.cpp`, `settings.cpp` и `sdkpersistentsettings.cpp`. Каждая правка меняла исполнимый файл. Время включает создание библиотеки и линковку. Проверку результатов проводили отдельно. На графике для GNU GCC 16.2.0 и ig++ exp2 по два запуска в противоположном порядке. Для lab5 четыре перестановки вариантов с разным числом мест и порогом группировки. Снижение порога само по себе здесь почти ничего не дало. Контроль с тремя правками подряд в одном файле повторили дважды на вариант.

Стенд с Ryzen 5 3600, Debian 13, Ninja и `-O0 -g`. Без PCH, объединения единиц трансляции и кеша объектов. PSS между сборками делит общие страницы между процессами пропорционально. Кратковременный пик во время компиляции может быть выше. В одной временной папке сравнивали объекты, зависимости, библиотеку и исполнимый файл. В отдельных запусках с `--check` каждый успешный запрос повторяли обычной компиляцией.

### Выгодно ли объединять два файла

![Статическая библиотека из двух компонентов Qt Quick и две правки](two-ru.svg)

В [плане Qt 6.8.2](pairs.py) из 8 691 команды с `--guards --minimum 2` подошли 2 152 файла вместо 1 716. Из 218 дополнительных пар в сборке на десяти потоках 180 компилировались с перекрытием по времени. Доля суммарной длительности подходящих команд выросла с 22,36% до 29,17%. Напрямую переводить её в ускорение нельзя.

Взяли файлы C++ для BusyIndicator и ProgressBar из Qt Quick. В Ninja разрешали компилировать их по очереди или одновременно при одинаковом `-j2`. Потом меняли по одному выражению в каждом файле. Этот опыт заканчивается созданием статической библиотеки.

* **По очереди** время сократилось с 7,451 до 6,923 с. Во всех четырёх повторах второму файлу пригодился разбор первого.
* **Одновременно** время выросло с 4,068 до 4,494 с. Оба процесса начали разбор сами. Зато следующие две правки заняли 5,804 с вместо 7,987 с. Памяти понадобилось больше. На незнакомом проекте лучше начать с обычного порога в три файла.

Для проверки отчётов выполни команды из раздела выше в этой папке. Для перепроверки по исходникам укажи архив Qt Creator 16.0.1 для `verify_pool.py --archive ФАЙЛ` и каталог с репозиториями Qt 6.8.2 для `pairs.py --git ПАПКА`.
