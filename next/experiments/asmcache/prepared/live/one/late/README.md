# Reusing compiler state after interprocedural analysis

**Two edits took 11.765 s against 42.172 s for ordinary GCC, a 3.585× speedup.**
The initial build cost an extra 6.873 s. With setup and both edits the
total was 39.752 s against 63.286 s, a 1.59× speedup. These measurements
cover one object file on one machine. [По-русски](#по-русски)

The input was Qt Creator 16.0.1 `src/plugins/lua/bindings/settings.cpp`,
GCC 16.2 on Linux x86-64, `-O0`, without a precompiled header. A is the
original. B changes `i <= options.size()` to `i < options.size()` on line
403. C also changes the return on line 512 from `TriState::Default` to
`TriState::Enabled`. Each edit starts independently from A.

### A second parser for checking edits

With `--prefix-probe` the main process and an independent checker both
stop after the same 1,203,094 header tokens. A child of the first process
continues through interprocedural analysis and remains available for
backend replay. A new child of the checker parses each edited file from
the same header boundary. The two parents must agree on token count,
include search hits, misses, directory count and total path bytes.
No identifier numbers are adjusted.

| Stage | Saved parser, s | Fresh GCC, s |
|---|---:|---:|
| Build plugin and check compiler | 1.008 | — |
| A including both checkpoints | 26.979 | 21.114 |
| Setup including A | **27.987** | **21.114** |
| B | 5.879 | 21.083 |
| C | 5.887 | 21.089 |
| B + C | **11.765** | **42.172** |
| Setup + B + C | **39.752** | **63.286** |

The checker took 1.387 s to start and then 0.463 s and 0.486 s to verify
the typed changes. Backend work took 4.402 s and 4.388 s. The two parser
parents reported 385,488 and 385,496 KiB resident. The process paused
before code generation reported 1,691,828 KiB. These processes can share
pages after a fork, so the sum would overstate physical usage. The
complete experiment with independent controls took 166.028 s.

### Fresh parser for every check

The [first run](../../results/late-amd64.json) used a fresh C++ parser for
each edit. The two edits were 2.93× faster and the whole sequence 1.56×.
The initial build including the plugin cost an extra 5.046 s.

| Stage | Fresh parser, s | Fresh GCC, s |
|---|---:|---:|
| Build plugin and check compiler | 1.096 | — |
| A including the live checkpoint | 25.048 | 21.098 |
| Setup including A | **26.144** | **21.098** |
| B | 7.196 | 21.103 |
| C | 7.205 | 21.106 |
| B + C | **14.401** | **42.209** |
| Setup + B + C | **40.545** | **63.306** |

Each cell rounds an unrounded sum to milliseconds. The experiment ran B
before its control and C after its control. There is one observation per
revision. Fresh verification ran separately and was mandatory. **The
first research run took 166.726 s**, including setup of the fixture
and the independent controls. The candidate column includes its own input,
state and output checks. It excludes the time spent compiling each revision
again with ordinary GCC to establish byte equality.

### Where the time went

In an earlier [parser experiment](../../README.md) GCC still spent most
of its time before generating the first function. Here the compiler stays
alive at the first `expand` gate after processing C++ and running
interprocedural analysis. Reaching the gate took 11.566 s, already included
in A. The paused process reported 1,683,016 KiB resident. The verified
in-memory copy of A held another 135,217,769 bytes of payload in the
runner. Neither figure measures peak memory for the process tree.

A new child starts from that checkpoint for each accepted revision. A
separate fresh C++ parse confirms the proposed change before the child
changes a GIMPLE statement. The compiler checks the remainder of the
translation unit through the last function.

| Included in candidate time | B, s | C, s |
|---|---:|---:|
| Input and state checks before replay | 0.366 | 0.368 |
| Fresh typed C++ probe | 1.744 | 1.768 |
| Child running the backend | 4.437 | 4.425 |
| Assembly of the candidate, overlapping the child | 1.990 | 1.992 |
| Checks after replay | 0.455 | 0.452 |

These stages overlap and omit smaller costs such as joining output. In
each edit GCC generated the first 901 functions. Of the 29,805 remaining
functions it regenerated 3,548 and skipped 26,257. The runner checked
every regenerated suffix body and every interval between bodies. It then
compared assembly, object, dependencies, diagnostics and status with fresh
controls. Both edits passed.

### Limits and refusal

Only **5 of 20 candidate sites** had the required unambiguous mapping in
the two runs above. The two tested changes exercise an integral comparison and a
return of a named object already read by the function. The code checks
the owner, source position, declaration and emitted statement. It rejects
ambiguous mappings, visible copies in another owner, clones, constexpr
and forced inlining. Two edits to one function are out of scope. The
smoke test checks a normal edit and four cases where an old value could
survive in a caller. It links and executes the outputs, including the
ordinary fallback.

The mapping and GIMPLE dumps alone cannot prove equivalence. Examples
from [the earlier function study](../../../../../functions/) show why.
Any refusal or difference invalidates the candidate. The runner starts
ordinary GCC again and reports the refusal separately. This prototype
requires a live process, private temporary files and fresh controls. It
has no user-facing compiler switch or installed cache.

### Extending the catalog to 58 sites

The [C++20 equality trial](../../results/bool-amd64.json) identified 53
additional sites with an unambiguous call, Boolean copy and branch. This
brought the catalog to **58 of 73 candidates** on the original file.
The fresh controls below exercised **one** of those new sites. The other
52 still need independent edits and object comparisons.

On line 101 B changed `key == "settingsKey"` to `key != "settingsKey"`.
C combined that change with the loop edit on line 403. This trial started
a fresh parser for each check. It used different edits from the two runs
above.

| Stage | Equality trial, s | Fresh GCC, s |
|---|---:|---:|
| A including plugin and preparation | 26.184 | 21.079 |
| B, equality | 7.069 | 21.075 |
| C, equality and loop | 7.165 | 21.165 |
| B + C | **14.234** | **42.241** |
| Setup + B + C | **40.418** | **63.319** |

Direct GCC took 2.97 times as long for the two edits.
Including setup the speedup was 1.57×. The research
run including all controls took 166.634 s. B needed the first 566
functions, then regenerated 3,611 and skipped 26,529. C needed 901,
regenerated 3,548 and skipped 26,257. Both matched the entire ordinary
assembly, object and dependencies, with the same diagnostics and status.

In the eight small programs, two edits qualified for replay and six ran
ordinary GCC. One defined a separate `operator!=` whose result deliberately
differs from negating `operator==`. Its original equality had a valid
mapping. Only parsing the new source revealed the different overload.
The original positive fixture also exposed a useful refusal. With PIE
GCC could prove the local equality function could never throw and remove
the intermediate copy. The positive fixture now has a real throwing path
for a null argument. The missing-copy case remains a negative test.

### Reproduce and audit

For a local check of the published numbers, run the following from the
repository root. No compiler or private inputs are required.

~~~sh
d=next/experiments/asmcache/prepared/live
python3 -B -Werror "$d/verify_results.py"
~~~

The verifier checks the SHA-256 and arithmetic of the reports for
[a fresh parser](../../results/late-amd64.json),
[a saved parser](../../results/prefix-amd64.json) and
[the equality edit](../../results/bool-amd64.json). The public files contain
no source, objects or compiler output. The private audit checked the saved
A, regenerated both selectors and checked control receipts. Its
`rerun = 0` indicates that the audit used the existing fresh controls.

On the isolated Linux rig, use the [combined compiler](../../README.md#fresh-measurement)
and a new directory for each trial. Record the private report hash immediately.
Supply the recorded value as `trusted_sha` for a later audit.

~~~sh
d=next/experiments/asmcache/prepared/live/one
image=/work/parser-trace/cc1plus
python3 -B -Werror "$d/late/smoke.py" "$image" /work --prefix-probe
python3 -B -Werror "$d/late/trial.py" /work/ide.tar.gz "$image" /work/late --prefix-probe
sha256sum /work/late/late.json
python3 -B -Werror "$d/publish.py" /work/ide.tar.gz "$image" \
  --run /work/late "$trusted_sha" --compact --out /work/late-numbers.json
~~~

Add `--repeat` to the audit for another complete trial with independent
controls. Omit `--prefix-probe` on smoke and trial to measure the fresh
parser version in another directory.

### Additional experiments

These options belong to the private scripts. Each trial uses a new
directory and the same fresh control policy.

* `smoke.py --bool-calls` and `trial.py --bool-line 101` exercise a
  different edit. B changes a string comparison from `==` to `!=`.
  C keeps the new comparison and adds the loop change. The C++20 probe
  must see a logical negation of the **same** equality function with the
  same reference parameter and narrow literal. The original call must
  feed just one Boolean copy used only by the branch. An independent
  inequality overload, proxy return, macro substitution or missing copy
  invalidates this path. A position in the catalog still needs the edited
  C++ check and a complete independent build.
* `trial.py --parallel-checks` runs the header scan and snapshot comparison
  alongside the typed probe. Both checks must pass before the runner
  requests backend work. After replay it repeats both checks alongside
  the comparison of generated functions and gaps. A shared interval is
  counted once even when both checks run at the same time.
* With `--prefix-probe --parallel-setup`, smoke and trial start the
  checker while the main worker processes C++. The measured overlap
  cannot exceed the time from the first header boundary to the first
  `expand`. Both parser sessions must be ready before A runs.
* `--eh-counter` on smoke and trial requires a compiler built with the
  [additional exception counter](../counter.py). The recording compares
  per-function counter movements with paired DWARF exception labels.
  Trial also accepts `--drop-reads` for functions that only read an
  already emitted constant. The complete byte checks still apply.

## По-русски

**Две правки заняли 11,765 с вместо 42,172 с у обычного GCC. Ускорение
составило 3,585×.** Первый запуск подорожал на 6,873 с. С учётом подготовки
и обеих правок весь цикл занял 39,752 с вместо 63,286 с, или 1,59×.
Это один объектный файл и один замер каждой версии на одной машине.

Из Qt Creator 16.0.1 взяли `src/plugins/lua/bindings/settings.cpp`.
Использовали GCC 16.2 на Linux x86-64, `-O0`, без PCH. A — исходный файл.
В B на строке 403 заменили `i <= options.size()` на `i < options.size()`.
В C к этой правке добавили замену `TriState::Default` на
`TriState::Enabled` в возврате на строке 512. Обе версии собрали из
одного состояния A независимо друг от друга.

### Отдельный парсер для проверки правок

С ключом `--prefix-probe` основной процесс и независимая проверка
останавливаются после одних и тех же 1 203 094 токенов заголовков.
Дочерний процесс первого парсера доходит до конца межпроцедурного
анализа и ждёт запросов на генерацию кода. Для каждой правки второй
парсер создаёт новый процесс, который начинает разбор с той же границы.
Сверяем число токенов, успешных поисков и промахов, количество каталогов
и суммарную длину путей у обоих парсеров.
Номера внутренних идентификаторов оставляем как есть.

| Этап | Сохранённый парсер, с | Обычный GCC, с |
|---|---:|---:|
| Сборка плагина и проверка компилятора | 1,008 | — |
| A с подготовкой обоих процессов | 26,979 | 21,114 |
| Подготовка вместе с A | **27,987** | **21,114** |
| B | 5,879 | 21,083 |
| C | 5,887 | 21,089 |
| B + C | **11,765** | **42,172** |
| Подготовка + B + C | **39,752** | **63,286** |

Запуск парсера для проверки занял 1,387 с, сами проверки — 0,463 и
0,486 с. Генерация кода заняла 4,402 и 4,388 с. Два парсера показали
385 488 и 385 496 КиБ резидентной памяти, процесс перед генерацией кода
показал 1 691 828 КиБ. После разветвления процессов часть страниц остаётся
общей, поэтому простое сложение завысит расход физической памяти.
Весь опыт с контрольными сборками занял 166,028 с.

### Новый парсер при каждой проверке

В [первом опыте](../../results/late-amd64.json) каждую правку проверял
заново запущенный парсер. Правки ускорились в 2,93 раза, весь цикл
в 1,56 раза. Первая сборка с плагином стоила на 5,046 с больше.

| Этап | Новый парсер, с | Обычный GCC, с |
|---|---:|---:|
| Сборка плагина и проверка компилятора | 1,096 | — |
| A вместе с сохранением состояния | 25,048 | 21,098 |
| Подготовка вместе с A | **26,144** | **21,098** |
| B | 7,196 | 21,103 |
| C | 7,205 | 21,106 |
| B + C | **14,401** | **42,209** |
| Подготовка + B + C | **40,545** | **63,306** |

Сначала складываем наносекунды, затем округляем. Для B сначала запустили
эксперимент, для C первым шёл обычный GCC. Собственные проверки входов,
состояния и результата включены в экспериментальное время. Дополнительно
каждую версию полностью компилировали обычным GCC и сверяли байты.
**Первый исследовательский запуск занял 166,726 с** вместе с подготовкой
тестового проекта и этими обязательными контрольными сборками.

### Откуда взялся выигрыш

В [предыдущем опыте с парсером](../../README.md) GCC тратил основное
время до генерации первой функции. Здесь процесс остаётся живым после
разбора C++ и межпроцедурного анализа, прямо перед первым проходом
`expand`. До этой точки он дошёл за 11,566 с. Они уже входят в стоимость A.
Резидентная память остановленного процесса составила 1 683 016 КиБ.
Отдельно в программе проверки хранилось 135 217 769 байт данных A.
Пиковый расход памяти всех процессов вместе пока неизвестен.

Для каждой правки запускается дочерний процесс из этого состояния.
Отдельный свежий разбор C++ подтверждает типы и смысл изменения перед
правкой внутреннего представления GCC. Дальше компилятор проходит до
самой последней функции.

| Часть измеренного времени | B, с | C, с |
|---|---:|---:|
| Проверки входов и состояния до запуска | 0,366 | 0,368 |
| Новый разбор C++ для проверки правки | 1,744 | 1,768 |
| Генерация кода в дочернем процессе | 4,437 | 4,425 |
| Ассемблер, параллельно дочернему процессу | 1,990 | 1,992 |
| Проверки после запуска | 0,455 | 0,452 |

Этапы перекрываются. Мелкие расходы, в том числе склейка результата,
остались за пределами этой разбивки. В обеих версиях GCC заново
сгенерировал первые 901 функцию. Из оставшихся 29 805 функций пришлось
повторно обработать 3 548, удалось пропустить 26 257. Проверили все заново
сгенерированные тела в этой части файла и все промежутки между функциями.
Ассемблерный текст, объектный файл, зависимости, диагностика и код
завершения совпали со свежим GCC для обеих правок.

### Границы применимости

В двух опытах выше однозначная связь между исходным кодом и внутренними
командами нашлась только **в 5 из 20 мест**. Менялись целочисленное сравнение и
возврат именованного объекта, который функция уже читает. Проверяем
функцию, координаты, объявление и сгенерированную команду. При
неоднозначности, найденной копии в другой функции, клонировании,
`constexpr` и принудительном встраивании отказываемся от ускорения.
Две правки в одной функции пока не поддерживаем. Малый тест собирает
и запускает программы для одной допустимой правки и четырёх ситуаций,
когда старое значение могло остаться в вызывающем коде.

Совпадение координат и распечаток GIMPLE само по себе ничего не гарантирует.
Есть [контрпримеры](../../../../../functions/). При отказе или расхождении
кандидат отбрасывается, программа заново запускает обычный GCC и отдельно
фиксирует отказ. Сейчас для опыта нужны живой процесс, закрытый временный
каталог и свежие контрольные сборки. Установленной опции компилятора пока нет.

### Расширение таблицы до 58 позиций

В [опыте со сравнением строк C++20](../../results/bool-amd64.json) нашлось
ещё 53 места, где можно однозначно связать вызов функции, копию bool и
условный переход. Всего в таблицу попали **58 из 73 кандидатов** исходного
файла. В двух контрольных сборках проверили **одно** из новых мест.
Для остальных 52 ещё нужны отдельные правки и сверка объектов.

В B на строке 101 заменили `key == "settingsKey"` на `key != "settingsKey"`.
В C добавили к этой замене правку цикла на строке 403. Для каждой проверки
парсер запускался заново. Набор правок здесь отличается от двух опытов выше.

| Этап | Опыт со сравнением, с | Обычный GCC, с |
|---|---:|---:|
| A с плагином и подготовкой | 26,184 | 21,079 |
| B, сравнение | 7,069 | 21,075 |
| C, сравнение и цикл | 7,165 | 21,165 |
| B + C | **14,234** | **42,241** |
| Подготовка + B + C | **40,418** | **63,319** |

Ускорение двух правок составило 2,97×, с учётом первой сборки — 1,57×.
Весь опыт с контролями занял 166,634 с. Для B обработали первые 566
функций, затем сгенерировали заново 3 611 и пропустили 26 529. Для C
соответствующие числа составили 901, 3 548 и 26 257. В обоих случаях
целиком совпали ассемблерный текст, объектный файл, зависимости,
диагностика и код завершения.

В восьми малых программах прошли две ускоренные правки и шесть возвратов
к обычному GCC. В одном случае специально определили `operator!=`, который
даёт другой ответ, чем отрицание результата `operator==`. Исходный вызов
прошёл отбор. Обнаружить иную перегрузку помог разбор изменённого кода.
Первый вариант положительного теста выявил ещё один повод для отказа.
С PIE компилятор смог доказать, что локальная функция сравнения никогда
не бросает исключений, и убрал промежуточную копию. В положительный
пример добавили ветку с исключением для нулевого аргумента. Случай без
копии сохранили как отдельный отрицательный тест.

### Проверка чисел

Команды выше проверяют числа для [нового](../../results/late-amd64.json)
и [сохранённого](../../results/prefix-amd64.json) парсера без исходников
или компилятора. На закрытом стенде отдельно проверили
снимок A, повторно построили оба варианта отбора функций и сверили
результаты контрольных сборок. Значение `rerun = 0` означает, что при
аудите использовали уже сделанные контрольные сборки. Ключ `--repeat`
запускает весь цикл заново. Чтобы проверить вариант с новым парсером,
убери `--prefix-probe` у малого теста и основного запуска. Для нового
опыта используй отдельный каталог.

### Дополнительные опыты

Это ключи исследовательских скриптов. Для каждого опыта нужен новый
каталог. Во всех режимах обязательны свежие контрольные сборки.

* `smoke.py --bool-calls` и `trial.py --bool-line 101` проверяют другую
  правку. В B сравнение строки меняется с `==` на `!=`. В C к нему
  добавляется правка цикла. Парсер C++20 должен подтвердить отрицание
  результата **той же** функции равенства с тем же ссылочным параметром
  и строковым литералом. Результат вызова должен попадать только в одну
  копию bool, которую читает лишь условие перехода. Если выбрана другая
  перегрузка, получен объект вместо bool, сработала подстановка макроса
  или пропала копия, ускорение отклоняется. Наличие позиции в таблице
  ещё не подтверждает допустимость правки.
* С `trial.py --parallel-checks` проверка заголовков и сверка снимка идут
  одновременно с разбором правки. Генерация кода начинается только
  после успешного завершения всех трёх проверок. Затем заголовки и снимок
  сверяются снова, параллельно проверке функций и промежутков. Общее
  время двух проверок учитывается один раз.
* С `--prefix-probe --parallel-setup` оба скрипта запускают проверяющий
  парсер, пока основной процесс разбирает C++. Перекрытие ограничено
  временем между границей заголовков и первым проходом `expand`.
  Для запуска A обязательно дождаться обоих процессов.
* Ключ `--eh-counter` у обоих скриптов требует компилятора с
  [дополнительным счётчиком исключений](../counter.py). Для каждой
  функции проверяем изменение счётчика по парным меткам DWARF.
  Ключ `--drop-reads` у `trial.py` позволяет пропускать функции, которые
  только читают уже выведенную константу. Все побайтовые проверки остаются.
