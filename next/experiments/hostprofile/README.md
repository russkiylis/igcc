# Does training on the new x86 compiler close the gap?

**Targeting x86-64-v3 still cost 1.53% on the nine Qt tasks.** The v3 compiler won 2 of 72 pairs. With the original shared BOLT profile the cost was 3.24% in the same experiment. Keep the generic x86-64 build and the existing CPU dispatch for specific routines. [По-русски](#по-русски)

![Compiler time for generic and v3 hosts, from zero](host-en.svg)

Training on the actual v3 executable removed all 2,805 stale function profiles that BOLT reported when applying the shared data. The v3 compiler then beat its own previous layout in 70 of 72 pairs. Its generic counterpart was also trained afresh. Both use the same target flags, compiler driver, libraries and assembler. The v3 flag is a requirement on the computer running the compiler. It does not enable AVX2 for the user's output by default.

### Timings

One invocation at a time on a Ryzen 5 3600. The test rotates four binaries, after a discarded warm-up. The original group covers eight distinct C++ files with one additional Debug variant. The shorter follow-up adds `-O2` to four tasks. No PCH, compiler session, object cache or application link. [How the columns are calculated](../#how-to-read-the-paired-tables). Negative means shorter time.

| Study | Trial / base | Paired | CPU | Sum | Omit one input | Pair wins | Task wins |
|---|---|---:|---:|---:|---:|---:|---:|
| `hostprofile` | wide_old / generic_old | +3.24% | +3.24% | +3.78% | +3.16% … +4.00% | 1/72 | 0/9 |
| `hostprofile` | wide_new / generic_new | +1.53% | +1.54% | +1.47% | +1.45% … +1.51% | 2/72 | 0/9 |
| `hostprofile` | generic_new / generic_old | +0.35% | +0.32% | +0.25% | +0.20% … +0.33% | 7/72 | 1/9 |
| `hostprofile` | wide_new / wide_old | -1.31% | -1.32% | -1.98% | -2.15% … -1.31% | 70/72 | 9/9 |
| `hostprofile` -O2 | wide_old / generic_old | +3.01% | +3.04% | +3.02% | +2.93% … +3.11% | 0/16 | 0/4 |
| `hostprofile` -O2 | wide_new / generic_new | +1.38% | +1.38% | +1.31% | +1.26% … +1.40% | 0/16 | 0/4 |
| `hostprofile` -O2 | generic_new / generic_old | +0.33% | +0.33% | +0.27% | +0.22% … +0.33% | 0/16 | 0/4 |
| `hostprofile` -O2 | wide_new / wide_old | -1.40% | -1.40% | -1.40% | -1.47% … -1.33% | 16/16 | 4/4 |

### Reproduction and limits

* [Two-job rebuild](repeat) from the [lab5 source archive](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab5). The two native images and the two old BOLT images match [the previous study](../hostisa/) by SHA-256. That study saw a 4.40% penalty with the shared profile. It was a separate run. The chart uses its measurements only for the pre-BOLT comparison.
* Each new profile starts from the same selection of hot functions, runs a JSON parser and a standard library example at two optimization levels, compares each object to a fresh compile and merges four recordings. The [audit](lineage.py) repeats the merge and checks the inputs, outputs and SHA-256 records. The original generic instrumentation used two workers, v3 used one. Both repetitions used one.
* Recording the profiles again changed the number of merged rows from 420,325 to 420,293 on generic and from 380,664 to 380,625 on v3. The executable sections also changed. Moving only the BOLT output paths in a separate control changed the note but preserved every executable section. Timings apply to the four recorded binaries. For reproducible distribution, pin the profile bytes along with the source.
* A [separate target test](targets.py) compared all four compilers in 28 C++ mode spellings for each of four target selections. The macro dumps, object files, dependencies and linked executables matched across the compilers for each selection. All 16 executions succeeded. The different target selections produced different code as expected. This is a focused compatibility check.

Run `python3 -B verify_host.py`, `python3 -B test_host.py` and `python3 -B plot.py --check` in this directory to check the measurements offline. [Raw reports](results/) · [Time the four compilers](time_host.py) · [Compare executable sections](sections.py)

## По-русски

**Даже после отдельного обучения сборка под x86-64-v3 потратила на 1,53% больше времени.** Она выиграла 2 пары из 72. В этом же опыте с общим профилем BOLT отставание составляло 3,24%. Для выпуска оставляем обычный x86-64 и выбор ускоренных функций по возможностям процессора.

![Время работы компилятора на девяти задачах Qt](host-ru.svg)

Со старым профилем BOLT посчитал данные 2 805 функций устаревшими. После обучения на самом v3 таких функций осталось ноль. Обновлённый v3 обошёл свою прежнюю версию в 70 парах из 72. Обычный вариант тоже получил собственный свежий профиль. У всех четырёх компиляторов одинаковые флаги пользовательского проекта, драйвер, библиотеки и ассемблер. Параметр v3 задаёт требования к процессору, на котором запускают компилятор. При сборке пользовательского кода AVX2 сам по себе не включается.

### Время работы

На Ryzen 5 3600 запускали по одной компиляции за раз. После прогрева каждый из четырёх вариантов одинаково часто стоял на каждом месте. В девяти задачах восемь разных файлов C++ и дополнительный вариант одного из них с отладочной информацией. На четырёх задачах отдельно добавили `-O2`. В замере нет PCH, сеансов, кеша объектов и линковки приложения. [Методика](../#по-русски). Отрицательное изменение означает экономию времени.

| Опыт | Вариант / база | Пары | CPU | Сумма | Без одного входа | Выиграно пар | Выиграно задач |
|---|---|---:|---:|---:|---:|---:|---:|
| `hostprofile` | wide_old / generic_old | +3,24% | +3,24% | +3,78% | +3,16% … +4,00% | 1/72 | 0/9 |
| `hostprofile` | wide_new / generic_new | +1,53% | +1,54% | +1,47% | +1,45% … +1,51% | 2/72 | 0/9 |
| `hostprofile` | generic_new / generic_old | +0,35% | +0,32% | +0,25% | +0,20% … +0,33% | 7/72 | 1/9 |
| `hostprofile` | wide_new / wide_old | -1,31% | -1,32% | -1,98% | -2,15% … -1,31% | 70/72 | 9/9 |
| `hostprofile` -O2 | wide_old / generic_old | +3,01% | +3,04% | +3,02% | +2,93% … +3,11% | 0/16 | 0/4 |
| `hostprofile` -O2 | wide_new / generic_new | +1,38% | +1,38% | +1,31% | +1,26% … +1,40% | 0/16 | 0/4 |
| `hostprofile` -O2 | generic_new / generic_old | +0,33% | +0,33% | +0,27% | +0,22% … +0,33% | 0/16 | 0/4 |
| `hostprofile` -O2 | wide_new / wide_old | -1,40% | -1,40% | -1,40% | -1,47% … -1,33% | 16/16 | 4/4 |

### Что перепроверили

* [Сборка с двумя заданиями](repeat) использовала [архив исходников lab5](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab5). Обе версии до BOLT и обе со старым профилем побитово совпали с [предыдущим опытом](../hostisa/#по-русски). В прошлой серии с общим профилем отставание составляло 4,40%. На графике из той серии взяты только измерения до BOLT.
* Для каждого нового профиля взяли один и тот же исходный список часто выполняемых функций. Собрали парсер JSON и пример со стандартной библиотекой на двух уровнях оптимизации. Каждый объект сверили с обычной компиляцией. [Проверка](lineage.py) заново объединяет четыре записи и сверяет хеши исходных данных и результатов. При первой подготовке профиля обычной версии у BOLT было два рабочих потока, для v3 один. Оба повтора прошли с одним потоком.
* При повторной записи профиля число строк после объединения изменилось с 420 325 до 420 293 для обычной версии и с 380 664 до 380 625 для v3. Изменились и исполняемые секции. В отдельной проверке смена путей BOLT изменила служебную запись, все шесть исполняемых секций совпали. Замеры относятся к четырём конкретным бинарникам. Для воспроизводимого выпуска вместе с исходниками нужно сохранять сами профили.
* [Проверили](targets.py) все четыре компилятора на 28 вариантах ключа стандарта C++ и четырёх настройках целевого процессора. Для каждой настройки совпали макросы, объектные файлы, зависимости и исполняемые файлы. Все 16 запусков прошли. Смена целевого процессора ожидаемо меняла код. Эта проверка охватывает только выбранные случаи.

Для проверки данных без стенда запусти в этом каталоге `python3 -B verify_host.py`, `python3 -B test_host.py` и `python3 -B plot.py --check`. [Исходные отчёты](results/) · [Программа замеров](time_host.py) · [Сверка машинного кода](sections.py)
