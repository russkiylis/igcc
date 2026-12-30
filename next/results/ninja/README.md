# How much of a Qt build creates static libraries?

**On a 36-minute clean build, Ninja spent 7.55 seconds with at least one static library task running.** All of that time overlapped other work. Speeding up archive creation can matter much more after an edit that rebuilds one large library and then links a program. [Measure your build](#measure-your-build) · [По-русски](#по-русски)

### Six existing builds, replayed

We used the original [Qt 6.8.2 logs](../qt6/) and checked their hashes against the published reports. These were separate clean builds with no precompiled headers, unity builds or object caches. Each row is one run, in seconds. The last job finishes just before Ninja exits.

| Target and compiler | Last job ends | Sum of .a tasks | Any .a active | .a alone | Any object active |
|---|---:|---:|---:|---:|---:|
| Qt, GCC 16.2 | 2173.980 | 8.546 | 7.546 | 0 | 1958.656 |
| Qt, igcc exp2 | 1913.773 | 7.903 | 6.828 | 0 | 1688.340 |
| Qt, Clang | 3174.924 | 13.746 | 13.073 | 0 | 2817.022 |
| QtCore, GCC 16.2 | 492.618 | 0.837 | 0.837 | 0 | 454.750 |
| QtCore, igcc exp1 | 430.171 | 0.828 | 0.828 | 0 | 392.958 |
| QtCore, Clang | 690.478 | 1.144 | 1.144 | 0 | 618.162 |

* Ryzen 5 3600, `-j10`, 8,691 object tasks and 59 static library tasks. The [older Core i3](../qt6/intel/) built QtCore at `-j4` with 358 objects and two static libraries. Its igcc run used exp1, which had a C++ exception handling problem. Use exp2 for new builds. Qt chose different compiler flags for Clang.
* The **sum** adds individual elapsed times, including simultaneous jobs. **Active** counts each millisecond once within a category. **Alone** counts time when no other category had a job running. Object tasks include the complete compile command. Static library tasks include the commands Ninja ran to produce a `.a`, including any indexing. Other outputs include generators and links unless you name a program.
* These intervals do not measure CPU time or the critical path. A task that overlaps other work can still delay a dependent task. A zero in the “alone” column cannot predict the gain from replacing a tool. To measure the effect, rebuild the same edits and compare total elapsed time.

### Measure your build

Download [ninja_time.py](../../tools/ninja_time.py) or use it in the igcc checkout. It needs Python 3.11+, reads the standard `.ninja_log` and never starts a build. From your project root, set `tool` and `build` to your paths. Use a configured Ninja directory and one successful build between the two commands.

~~~sh
tool=/path/to/igcc/next/tools/ninja_time.py
build=out/manual
logs=$(mktemp -d)
python3 -B "$tool" mark "$build" "$logs/before.json" &&
  cmake --build "$build" -j2 &&
  python3 -B "$tool" read "$build" "$logs/before.json" &&
  python3 -B "$tool" read "$build" "$logs/before.json" --json > "$logs/times.json"
~~~

With an open igcc-lab session, mark the log in a second terminal. Make one edit, trigger one build in the original terminal and wait for the prompt before reading the result. Use a new marker for every edit. Avoid concurrent builds. To label a program, add `--program bin/app` using its exact Ninja output path. To inspect a log known to contain a single invocation, run `python3 -B "$tool" single FILE`.

The tool groups entries by start, end and command hash. This avoids counting generated headers and sources from a single command several times. It infers categories from output names, so custom commands can be misclassified. It accepts log versions 5–7 up to 256 MiB. If Ninja rewrites the log, repeat with a fresh marker. It cannot always detect multiple builds in the same interval. A build with no new logged outputs can still take time. Measure wall time separately.

Keep the marker and raw log local. The summary from `--json` contains only categories, counts and times. Review it before sharing. To check the published [totals](totals.json), run `python3 -B next/results/ninja/replay.py` at the repository root. This combines published object intervals with the [remaining intervals](outside_objects.json.gz), stripped of paths and command keys. Use `--ryzen DIR --intel DIR` to check the original three `real-*.ninja_log` files per host as well.

## По-русски

**При чистой сборке Qt за 36 минут задачи создания статических библиотек были активны всего 7,55 секунды.** Всё это время Ninja выполняла и другие задачи. После правки одного файла большая библиотека может занимать куда более заметную часть пересборки.

### Что показали шесть журналов

Взяли исходные журналы [сборок Qt 6.8.2](../qt6/#по-русски) и сверили контрольные суммы с опубликованными данными. В каждой строке один чистый запуск без PCH, unity и кеша объектов. Время указано в секундах. Первое число показывает время от запуска Ninja до завершения последней задачи.

| Цель и компилятор | До конца задач | Сумма для .a | Активны .a | Только .a | Активна компиляция |
|---|---:|---:|---:|---:|---:|
| Qt, GCC 16.2 | 2173,980 | 8,546 | 7,546 | 0 | 1958,656 |
| Qt, igcc exp2 | 1913,773 | 7,903 | 6,828 | 0 | 1688,340 |
| Qt, Clang | 3174,924 | 13,746 | 13,073 | 0 | 2817,022 |
| QtCore, GCC 16.2 | 492,618 | 0,837 | 0,837 | 0 | 454,750 |
| QtCore, igcc exp1 | 430,171 | 0,828 | 0,828 | 0 | 392,958 |
| QtCore, Clang | 690,478 | 1,144 | 1,144 | 0 | 618,162 |

* На Ryzen 5 3600 с `-j10` собрали 8 691 объект и 59 статических библиотек. На [старом Core i3](../qt6/intel/) с `-j4` собирали QtCore, 358 объектов и две библиотеки. В том замере на Intel работал exp1 с ошибкой обработки исключений C++. Для новой сборки используй exp2. Для Clang сама Qt выбрала другие флаги.
* **Сумма** складывает длительности всех задач, даже параллельных. **Активно** учитывает каждую миллисекунду один раз в пределах своей категории. **Отдельно** показывает, сколько времени работали только задачи этой категории. У объекта учитывается вся команда компиляции, у `.a` создание библиотеки вместе с индексацией. В остальных задачах остаются генераторы, линковка и другие команды.
* По этим интервалам нельзя определить загрузку процессора или критический путь сборки. Даже при полном перекрытии по времени библиотека может задержать зависимую от неё задачу. Для оценки выигрыша меняй инструмент и сравнивай полное время на одинаковых правках.

### Как проверить свой проект

Скачай [ninja_time.py](../../tools/ninja_time.py) или возьми его из репозитория. Нужен Python 3.11 или новее. Скрипт читает обычный журнал `.ninja_log`, сборку запускаешь ты. Из корня проекта укажи путь к скрипту и уже настроенной папке Ninja. Между отметкой и чтением должен пройти ровно один успешный запуск.

~~~sh
tool=/путь/к/igcc/next/tools/ninja_time.py
build=out/manual
logs=$(mktemp -d)
python3 -B "$tool" mark "$build" "$logs/before.json" &&
  cmake --build "$build" -j2 &&
  python3 -B "$tool" read "$build" "$logs/before.json" --lang ru &&
  python3 -B "$tool" read "$build" "$logs/before.json" --json > "$logs/times.json"
~~~

Если открыт сеанс igcc-lab, поставь отметку во втором терминале. Измени код и запусти одну пересборку в первом. Дождись приглашения и прочитай результат во втором. На каждую правку ставь новую отметку. Не запускай одновременно другую сборку. Чтобы выделить программу в отдельную строку, добавь `--program bin/app` с точным путём из журнала Ninja. Для журнала с единственным запуском подойдёт `python3 -B "$tool" single ФАЙЛ --lang ru`.

Скрипт объединяет записи с одинаковыми временем начала, временем завершения и хешем команды. Так один генератор с несколькими выходами учитывается один раз. Категория определяется по именам выходов, поэтому у нестандартных команд возможны ошибки. Поддерживаются журналы версий 5–7 до 256 МиБ. Если Ninja переписала журнал, повтори замер с новой отметкой. Несколько запусков между отметками удаётся распознать не всегда. Даже при отсутствии новых записей сборка может занять время. Отдельно измерь длительность всей команды.

Отметку и сырой журнал оставь у себя. В сводке `--json` будут только категории, количества и время. Перед отправкой просмотри её. Из корня репозитория команда `python3 -B next/results/ninja/replay.py` проверит [сводку](totals.json) по опубликованным интервалам компиляции и [остальным интервалам](outside_objects.json.gz) без путей и хешей команд. С параметрами `--ryzen ПАПКА --intel ПАПКА` можно сверить ещё и три исходных журнала `real-*.ninja_log` для каждой машины.
