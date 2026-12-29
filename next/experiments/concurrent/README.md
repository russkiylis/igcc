# Run a C++ check while the assembler works

**26.99 s → 2.19 s for two specific edits in Qt Creator's `settings.cpp`** compared with unmodified GCC 16.2. In four ordered rotations the experimental rebuilds took 2.18–2.20 s. The same algorithm with one active task took 3.75 s. [По-русски](#по-русски)

![Time through object generation for two controlled source edits](comparison-en.svg)

**This is a research result on a single input.** The compiler retains 1.61 GiB of resident memory, an 80 MB assembly file and the original dependency list. Five expression sites in two functions matched on this source. A full compiler invocation is still required as an independent check. No Debian package uses this algorithm.

**Follow-up tests.** A [forced inline copy](../copied_body/) still returned the previous answer. On [eight other Qt inputs](../expression_sites/), two out of six attempted object updates disagreed with a full compile. Keep the independent comparison.

### What changed

The [serial experiment](../splice/) ran a fresh C++ compiler first. It stopped after observing the affected expressions, then a saved GCC process generated a prefix of the assembly, joined it to the previous suffix and assembled the file. The new [scheduler](overlap.py) runs the C++ check concurrently. While the check runs, a worker generates and assembles a private candidate using a [prediction](predict.py). It can use a comparison with a known mapping or an object already referenced by a return in the same function.

The independent C++ compiler must confirm the predicted operator, location and declaration identities. A difference causes the temporary results to be discarded. The [constexpr check](../constant_use/) excludes certain unsafe expressions before selection. This still cannot rule out all effects on other declarations or diagnostics. The harness checks the actual output against full compilations by both ordinary compilers. All 16 timed rebuilds produced matching objects, dependency bytes, diagnostics and exit status. In the first rotation the entire assembly from each experimental path also matched a fresh `-S` compilation. These full validation runs are outside the timing.

### Conditions

* Qt Creator 16.0.1, Lua bindings, line 403 changes `<=` to `<`, line 512 returns `TriState::Enabled` instead of `TriState::Default`. Each trial uses the same two changes against the original state. No link or precompiled headers. The edited object is generated again each time.
* On one amd64 host the ordinary paths share the GCC driver, binutils, runtime and headers. The GNU control selects the original 16.2 `cc1plus` via `-B`. The other control uses the packaged ig++ exp2 engine. Optimizations and debug info are off. Only the parallel prototype can have two active tasks.
* Initial compilation including state capture took 20.85 s, compared with 19.83 s for ordinary ig++ and 27.13 s for GCC on this run. The bars show medians for subsequent edits. Speedups are medians of the ratios in the four rounds. Each method occupies every position once and follows every other method once.
* The fresh C++ check took 1,631 ms. Generating the assembly prefix took 270 ms and joining the pieces 69 ms. The assembler took 1,849 ms, with 1,290 ms overlapping the fresh check. Those intervals cannot be added. The parallel schedule alone accounted for **1.71×** against the same serial algorithm.

[Raw measurements](results/) · [Both compilers](time_pair.py) · [Guarded runner](time_safe.py) · [Checks](verify_pair.py)

For the archived evidence run `python3 -B test_predict.py`, `python3 -B verify_pair.py` and `python3 -B chart.py --check`. The two pilot runs are kept separate. Only the four guarded rotations are plotted. The filename `safe-full` records the constexpr check, not a guarantee for other changes.

## По-русски

**Что показали следующие тесты.** В [принудительно встроенной копии](../copied_body/#по-русски) сохранился старый ответ. На [других файлах Qt](../expression_sites/#по-русски) два из шести объектов разошлись с обычной сборкой. Полную независимую проверку сохраняем.

**26,99 → 2,19 с на двух конкретных изменениях в одном файле Qt Creator.** В четырёх кругах ускорение относительно GNU GCC 16.2 составило 12,31 раза по медиане, относительно обычного ig++ exp2 — 9,04 раза. Из них 1,71 раза дал переход от последовательной работы к одновременной.

![Замеры времени до готового объекта на двух изменениях](comparison-ru.svg)

**Это результат исследования, который нельзя переносить на весь проект.** Для одного `settings.cpp` сохранённый GCC занял 1,61 ГиБ памяти. Дополнительно нужны 80 МБ ассемблера и старый список зависимостей. В исходнике нашлось пять подходящих мест всего в двух функциях. В пакеты этот режим не входит.

[Предыдущий вариант](../splice/#по-русски) сначала поручал свежему GCC разобраться с новыми выражениями. Теперь [планировщик](overlap.py) сразу запускает две задачи. Первая разбирает изменённый C++. Вторая по [предположению](predict.py) о новом операторе или уже известном объекте получает код из сохранённого GCC и собирает временный объектный файл. Разбор должен подтвердить оператор, расположение и номера объявлений. При расхождении временный результат удаляется. [Проверка constexpr](../constant_use/#по-русски) дополнительно исключает некоторые опасные случаи.

Даже при совпадении этих данных правка может повлиять на другие функции или диагностику. Поэтому на каждом шаге отдельно проверяем выход двух обычных компиляторов. Во всех 16 запусках совпали объектные файлы, зависимости, сообщения и коды возврата. В первом круге проверили также все байты ассемблера обоих прототипов. Время полной контрольной компиляции в столбики не включено.

Взяли Qt Creator 16.0.1, плагин Lua. В строке 403 заменили `<=` на `<`. В строке 512 вернули `TriState::Enabled` вместо `TriState::Default`. Каждый раз применяли обе правки к исходному сохранённому состоянию. Объект создавался заново. Сборка без PCH и линковки, один компьютер amd64, `-O0 -g0`, общие драйвер GCC, заголовки, системные утилиты и библиотеки. Исходный `cc1plus` из GNU GCC 16.2 выбирался через `-B`. Только параллельный вариант мог задействовать две задачи одновременно.

Начальная сборка с сохранением состояния заняла 20,85 с против 19,83 с у обычного ig++ и 27,13 с у GCC. На графике медианы последующих пересборок. Порядок чередовали так, что каждый вариант по одному разу оказывался на каждом месте и после каждого другого варианта. Два предварительных прогона в график не входят.

Повторный разбор C++ занял 1631 мс. Генерация начала ассемблера — 270 мс, соединение участков — 69 мс. Ассемблер работал 1849 мс, из них 1290 мс одновременно с разбором. Складывать эти интервалы нельзя.

[Исходные данные](results/) · [Проверка](verify_pair.py) · [Построение графика](chart.py)
