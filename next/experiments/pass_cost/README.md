# Which part of GCC still costs time after an edit?

[По-русски](#по-русски) · [Timed edit sessions](../focus/) · [Pass manager trial](../manager/) · [Two Lua bindings](large/)

**Compiling `sdktool/main.cpp` from a prepared header state still runs 42,949 compiler passes across 963 functions.** The time before the interprocedural passes takes 61.2% of the measured interval. Two separate instruments narrow down where further changes could help. Neither tool is installed with igcc.

### Where time went

Each row covers GCC 16.2 lab2 running normally and a new worker resuming after the initial includes. The program stays fixed. The first two columns are mean instrumented milliseconds inside the compiler. The remaining columns divide the resumed interval into non-overlapping stages.

| Source | Regular | Resumed | Before IPA | IPA | Between | Per function |
|---|---:|---:|---:|---:|---:|---:|
| main | 1404.8 | 557.2 | 61.2% | 4.3% | 1.2% | 33.3% |
| findkeyoperation | 1042.9 | 271.4 | 71.8% | 2.7% | 1.3% | 24.1% |
| getoperation | 1063.9 | 293.4 | 67.6% | 3.0% | 1.4% | 28.0% |
| rmdeviceoperation | 1064.7 | 289.3 | 70.3% | 2.9% | 1.3% | 25.5% |
| addkitoperation | 1357.5 | 525.3 | 57.1% | 4.1% | 1.1% | 37.7% |
| lexer | 691.1 | 254.1 | 39.8% | 8.7% | 1.9% | 49.5% |
| main with debug info | 1573.5 | 693.9 | 60.7% | 3.5% | 7.0% | 28.7% |
| QtConcurrent with debug info | 1983.9 | 898.3 | 55.8% | 11.5% | 7.2% | 25.5% |

[events.cc](events.cc) uses the unit, interprocedural analysis (IPA), function, pass and garbage collection callbacks. Its monotonic clock restarts in the worker. Setup, the assembler and the linker are outside these intervals. Collection time overlaps stages. A pass interval includes scheduling up to the next callback or function end. On resumed `main.cpp`, register allocation (`ira`) accounts for 8.7% and `reload` for 7.1%. Individual shares are rounded. Use the [unmodified end-to-end runs](../focus/) for actual build speed.

### Which code was running?

[sample.cc](sample.cc) periodically samples the current instruction inside the test compiler itself. Only this one process sets a timer and its own child resets it on fork. [sample.py](sample.py) uses the compiler's symbol table and retains aggregate counts. Shared libraries are grouped separately, raw offsets are discarded. A sample measures where the CPU was, with no caller or invocation count. Inlining and timer granularity limit precision.

Across five sdktool inputs and 12 pairs per input, 3,675 samples landed before IPA in resumed workers. The largest named bins included `cp_fold` (177), `tsubst` (160), `walk_tree_1` (145), `variably_modified_type_p` (112) and `cp_fold_immediate_r` (109). Another 286 were outside the compiler text. Of 2,087 later samples, 109 were in `process_bb_for_costs`. These counts guide experiments. Their fractions are not predicted speedups.

### Check the data

```sh
python3 -B next/experiments/pass_cost/test_cost.py
python3 -B next/experiments/pass_cost/verify_cost.py
```

The optional `--creator` archive and `--qt` source let the verifier check original input hashes. To collect fresh data in the Linux research workspace, use the matching lab2, exp2, GCC plugin headers, Qt, CMake, Ninja and the Qt Creator inputs used by [focus](../focus/) and [the language plugins](../siblings/). Give each output a new name. The compiler runs one file at a time.

```sh
cd next/experiments/pass_cost
units='main findkeyoperation getoperation rmdeviceoperation addkitoperation lexer'
python3 -B observe.py "$CREATOR" "$QT_TASK" ordinary.json.gz --cases $units --repeat 3
python3 -B observe.py "$CREATOR" "$QT_TASK" debug.json.gz --cases main-debug tasks --repeat 2
python3 -B sample.py "$CREATOR" samples.json.gz --cases $units --repeat 12
```

Every result is compared with an uninstrumented compiler for object bytes, dependencies, exit status and diagnostic bytes after removing probe records. With debug information, an initial control detected the plugin path in `DW_AT_producer`. Only `.debug_str` and `.rela.debug_info` differed. Both profiled debug jobs and their controls therefore used `-gno-record-gcc-switches`. Actual edit benchmarks keep the user's settings.

## По-русски

**После загрузки готовых заголовков в `main.cpp` всё равно остаётся 963 функции и 42 949 запусков проходов GCC.** До этапа, на котором компилятор анализирует связи между функциями (IPA), уходит 61,2% времени. На обработку отдельных функций приходится 33,3%. Из общего времени 8,7% занимает интервал распределения регистров `ira`, ещё 7,1% — `reload`.

В таблице сверху первые две колонки показывают среднее время в миллисекундах внутри GCC при обычном старте и после загрузки заголовков. Дальше идут доли времени при повторе. У лексера на обработку функций уходит почти половина времени, у `findkeyoperation.cpp` всего четверть. Поэтому полезно проверять одну и ту же идею на нескольких файлах.

[Первый модуль](events.cc) отмечает начало и конец этапов. Отсчёт в дочернем процессе начинается заново. В интервал отдельного прохода попадает и работа диспетчера до следующего события. Время сборщика мусора пересекается с основными этапами. Подготовка заголовков, ассемблирование и линковка за рамками измерения. Для оценки времени до готовой программы смотри [серии с правками](../focus/#по-русски).

[Второй модуль](sample.cc) периодически смотрит, какую инструкцию выполняет сам опытный компилятор. Из 3 675 наблюдений до IPA на пяти файлах sdktool в дочерних процессах 177 пришлись на свёртку выражений `cp_fold`, 160 на подстановку аргументов шаблонов `tsubst`, 145 на обход дерева `walk_tree_1`, 112 на проверку переменного размера типов и 109 на `cp_fold_immediate_r`. Эти числа помогают выбирать места для опытов. По ним нельзя узнать точное число вызовов или обещать конкретный выигрыш.

Для измерений с отладочной информацией нашли разницу в двух секциях объекта. GCC записывал путь к модулю в `DW_AT_producer`. Для профилирования и его контроля отключили запись параметров через `-gno-record-gcc-switches`. Обычные замеры правок сохранили исходные флаги. Сверили объекты, зависимости, сообщения и код выхода. Команды проверки приведены выше. Оба модуля остаются в исследовательской папке.
