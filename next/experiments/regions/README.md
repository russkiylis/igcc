# Reusing a disk entry after an unseen header edit

**Can a compiler prove that a change occurred in code this translation unit skipped?** This experiment asks GCC to record selected tokens it discarded. It keeps several outputs under `build/.igcc-regions` and starts a new compiler process on a miss. [По-русски](#по-русски)

**Research only.** Neither the released compiler nor igcc-lab reads this cache. Every proposed hit is independently compiled from scratch and compared before the experiment accepts the result. Timings exclude that extra validation. Never point the trial at a working build.

### What changed

Four [Qt Creator 16.0.1 source files](../angle/sources.py) share an extra configuration header from [the test](trial.py). One method uses an integer from the enabled branch. The other three translations skip that branch. This is a constructed workload with a known 3/4 reuse opportunity. Real projects can have a very different mix.

1. Compile all four with the setting at 311. Save the products, dependencies, header bytes and lookup information.
2. Change the shared setting to 317, then 421, then 597. Each value is new. Rebuild the affected command, attempt to restore the other three.
3. Restore 311. This measures an ordinary cache hit, separately from a new edit.
4. Modify the body of the active method twice, then return to its first modification. **Both new body edits must miss.** The return should hit.

No PCH, unity builds, ccache, long-running compiler or reused process memory. Each report covers 23 comparisons and nine stored entries. Clean, edited and restored inputs use different code paths. The two paths below run at the same absolute location because debug information can contain the build directory.

### How often is this possible?

We also [checked the four unmodified sources](coverage/) with their real headers. Only **14 of 471** distinct source and Qt header pairs contained an eligible position. None of eight pairs involving the project's own headers did. Changing a threshold in QtConcurrent let the sequential consumer reuse its assembly, while the parallel consumer needed fresh code. This limits the practical reach of the timing experiment below. A count of eligible positions cannot predict a cache hit rate.

### Debian 13 on Ryzen, including a link

**4.60 to 1.47 seconds for a new header value, 1.27 to 1.35 seconds for a new method edit.** On a miss the ordinary ig++ exp2 compiler can win. Restoring a previous method body took 0.27 seconds. This is a different operation from building a new version for the first time.

![First build, new edits and reversions](linked/times-en.svg)

[The linked test](linked.py) uses debug information, separate function and data sections, GNU ar, GNU ld.bfd and Qt 6.8.2. Every step recreates the archive and links the program. Only the method edits and their reversal request a single compilation. The header steps request four. Timings cover these sequential commands including cache work. The fixed test main, inspection, execution, independent validation, Ninja and IDE overhead are outside the measurements.

All [eight states per side](linked/results/amd-linked.json) matched on objects, dependencies, complete archive, executable and program output. Six executables were distinct. Two returned to earlier versions. The link map and symbols confirm all four objects contributed.

Separate [direct](results/amd-direct.json) and [preprocessor recheck](results/amd-recheck.json) runs stop at object files and use different flags from the link test. On the new header values their medians were **1.23 s** and **2.09 s** against **4.36 s** for fresh compilation. All 23 object and dependency pairs matched across both paths. Nine direct entries occupied 8,998,802 logical bytes.

[Shared header checks](batch/LIVE.md) reduced the cache lookup time by another 55 ms on Ryzen in a separate test. That trial assumes an input tree that stays still across the four commands. It stops before linking.

See the [47-unit permissions comparison](featurewide/), [restart with a second Qt flag](featuredates/), [sharing checks](featurebatch/), [linked program](featurelink/) and [parallel rebuilds with 2 or 12 jobs](featureparallel/RESULTS.md). A [CMake and Ninja trial](featureninja/) checks the full dependency graph and verifies a second build does no work. The trials use a private copy of the Qt headers and a frozen input tree.

The [first five preselected edits](featureholdout/RESULTS.md) include a case where every object needed a rebuild. [The C++ group index](featureindex/RESULTS.md) checks 7,533 paths in one pass when restoration is possible. The [selective replay](featureimpact/replay/) now has a [linked test on two simultaneous edits](featuremix/). At two jobs it kept 40 objects and brought a 29.63 s build down to 6.74 s. See the [assembler inputs](featureasm/), [driver checks](featureasmproof/) and [path identity](featurepaths/) for cases that need stronger evidence than an ordinary depfile.

[Qt feature switches](features/) need extra checks. A seemingly unused macro can change debug information or cause a diagnostic. These checks are outside the timing above.

### macOS host, Linux target

The arm64 host ran Apple Clang-built GCC 16.2 frontends targeting x86-64 Linux. The control uses igcc exp2 sources. This test stops after writing assembly with `-O0 -g`. Each cell is the elapsed time in seconds for **all four commands in sequence**. New header times are medians across three distinct values. Initial and return times are single runs. The separate reference column belongs to the paired run for that row.

| Cache path | First build, reference / trial | New header, reference / trial | Revert header, reference / trial |
|---|---:|---:|---:|
| [Recheck with the preprocessor](results/mac-recheck.json) | 5.21 / 7.31 | 5.65 / 3.64 | 4.83 / 1.86 |
| [Direct lookup](results/mac-direct.json) | 4.59 / 4.29 | **5.25 / 1.42** | 4.89 / 0.20 |

The direct cache used 15,751,330 logical bytes. For a new header value it saved about 73% of these four commands' combined time. No change to cold build speed can be inferred from one pair. This test does not measure a native x86 compiler, the assembler, a linker, an IDE or a complete project. Across the two paths, all 23 assembly outputs and all 23 dependency files matched, including compiler misses.

### Why matching preprocessed text is insufficient

* In the earlier [macro experiment](../../../review/cache/) two inputs with the same preprocessed text produced different objects. Here the [first path](store.py) also checks individual inputs and exact byte offsets.
* The [GCC changes](generate.py) are confined to four libcpp files and the include directory scanner. [The token probe](regions.inc) runs after directives and deferred pragmas, for ordinary tokens discarded by a conditional. It identifies complete nonzero decimal tokens of at most 18 digits. The harness restricts changes to those positions, with identical width and surrounding bytes in one simple ASCII header visited once. It declines ambiguous spellings, splices and multiple visits.
* The [direct path](direct.py) rereads every observed positive input. Its [lookup log](lookups.inc) covers search directories, missing candidates, PCH lookups and files tested by the preprocessor. A new higher-priority header, a directory that used to be absent, a changed alias or an unexpected input invalidates reuse. GCC can discard two equal headers at different paths with `#pragma once`. The experiment rejects such ambiguous cases, including a UTF-8 byte order mark on the other input.
* In an earlier prototype, changing only the time of a system header containing `__TIMESTAMP__` produced stale assembly despite `-Werror=date-time`. [The compiler probe](probe_regions.py) tests both direct and token-pasted expansions. The direct variant now declines time-dependent macros, `__has_embed` and `#pragma GCC dependency`.

The harness owns its temporary sources, cache and command lines. It requires trusted local files, an unchanged toolchain and an input tree that stays still during a compilation. It does not track arbitrary assembler files, custom plugins, simultaneous generators or external build steps. The harness refuses unsupported conditions or stops on a disagreement. The private cache contains paths and generated code. Remove the experiment directory to discard it.

### Reproduce

From the repository root, with Python 3.11 or newer, check the archived reports and run the offline tests.

~~~sh
e=next/experiments/regions
python3 -B "$e/verify_regions.py"
python3 -B "$e/chart.py" --check
python3 -B -Werror -m unittest discover -s "$e" -p 'test_*.py'
~~~

For a host-only compiler check on an Apple Silicon Mac with Xcode command-line tools and GMP, MPFR and MPC under Homebrew's opt directory, use a fresh directory and the GNU GCC 16.2 source archive. The [script](cross) verifies the source hashes and builds only compiler tools. It does not install them.

~~~sh
bash "$e/cross" "$GCC_ARCHIVE" "$NEW_CROSS_DIR"
~~~

For the Qt assembly trial supply the extracted original QmlPuppetCommunication source directory and a local sysroot containing the Debian 13 amd64 headers, Linux UAPI, Qt 6.8.2 Core, Gui and Core private headers and the igcc exp2 C++ headers in their installed layout. Use absolute paths in the shell variables. For a second run move only the disposable first output directory aside. Both destinations and both reports must be new.

~~~sh
base="$NEW_CROSS_DIR/obj/gcc/cc1plus"
trace="$NEW_CROSS_DIR/trace/cc1plus"
python3 -B "$e/trial.py" "$base" "$trace" "$QMLCOMM" "$NEW" direct.json --sysroot "$SYSROOT" --direct &&
  mv -n "$NEW" "$NEW-direct" &&
  python3 -B "$e/trial.py" "$base" "$trace" "$QMLCOMM" "$NEW" recheck.json --sysroot "$SYSROOT"
python3 -B "$e/verify_regions.py" --control "$base" --trial "$trace" --source "$QMLCOMM" \
  --sysroot "$SYSROOT" direct.json recheck.json
~~~

For a native trial use a private Debian 13 amd64 [GCC 16.2 build tree](../../angles/RESULTS.md#independent-package-build) with the matching igcc exp2 tools and Qt development packages. Keep the previous GCC object paths. The [build script](build) expects `native` and `src-igcc` under `WORK` and relinks a separate compiler. Set `PRIVATE` to the unpacked Qt private development package root or `/` if installed. Use fresh paths for all outputs.

~~~sh
base=/usr/lib/igcc/toolchains/16/bin/g++
bash "$e/build" "$WORK" "$TRACE" &&
  python3 -B "$e/probe_regions.py" "$("$base" -print-prog-name=cc1plus)" "$TRACE/cc1plus" &&
  python3 -B "$e/linked.py" "$base" "$TRACE/cxx" "$QMLCOMM" "$NEW" linked.json --private "$PRIVATE" --direct &&
  python3 -B "$e/test_linked.py" --report linked.json
~~~

## По-русски

**Можно ли вернуть объект из кеша, когда такой версии общего заголовка ещё не было?** Для узкого случая мы научили GCC записывать позиции некоторых чисел в пропущенной ветке препроцессора. Кеш хранит несколько версий результата на диске в `build/.igcc-regions`. Живой процесс компилятора между правками не нужен.

**Это исследовательский стенд.** Обычный igcc и igcc-lab не читают этот кеш. Каждый предполагаемый результат дополнительно проверяет полная независимая компиляция. Время этой проверки в таблицу не входит. Не направляй опыт на рабочую сборку.

### Что именно меняем

Взяли [четыре файла Qt Creator 16.0.1](../angle/sources.py), добавили [тестовый общий заголовок](trial.py) и использовали его значение в одном методе. В трёх остальных единицах трансляции препроцессор пропускает эту ветку. Соотношение три из четырёх задано условиями опыта. На своём проекте его придётся измерить заново.

Сначала собираем версию со значением 311. Затем по очереди ставим 317, 421 и 597. Каждый раз изменяется результат одного файла, остальные три проверяем на совпадение с кешем. Возвращаем 311 и отдельно измеряем повтор уже известной версии. Затем дважды меняем тело метода и возвращаем первую правку. **Обе новые правки тела требуют полной компиляции.** Возврат находит готовый результат. На каждый отчёт приходится 23 сравнения и девять записей на диске. PCH, unity, ccache и долгоживущих процессов нет.

### Как часто это может пригодиться

[Проверили и четыре исходных файла без изменений](coverage/#по-русски). Подходящие позиции нашлись только в **14 из 471** пары «исходник и заголовок Qt». Во всех восьми парах с заголовками самого проекта подходящих мест не оказалось. При изменении порога в QtConcurrent удалось повторно использовать ассемблер последовательной версии, а для параллельной понадобился новый код. Это ограничивает область применения опыта. По числу подходящих позиций нельзя судить о частоте попаданий в кеш.

### Debian 13 на Ryzen, включая линковку

**Для новой правки заголовка время сократилось с 4,60 до 1,47 с. Для новой правки метода выросло с 1,27 до 1,35 с.** На промахе обычный ig++ exp2 может оказаться быстрее. Возврат уже собранной версии метода занял 0,27 с. Эту операцию считаем отдельно.

![Первая сборка, правки и возврат к прошлым версиям](linked/times-ru.svg)

[В опыте с линковкой](linked.py) использовали отладочную информацию, отдельные секции функций и данных, GNU ar, GNU ld.bfd и Qt 6.8.2. На каждом шаге заново создавали статическую библиотеку и линковали программу. При изменении метода и откате запрашивали компиляцию одного файла, при правке заголовка всех четырёх. В общее время включили работу кеша. За пределами замера остаются однократная сборка проверочного main, запуск программы и независимая сверка. Ninja и IDE в опыте не участвуют.

Для [восьми состояний с обеих сторон](linked/results/amd-linked.json) совпали объекты, зависимости, вся библиотека, исполняемый файл и ответ программы. Получили шесть разных программ и два возврата к прежним версиям. По карте линковки и символам проверили использование всех четырёх объектов.

Отдельные опыты с [прямой проверкой](results/amd-direct.json) и [повторным запуском препроцессора](results/amd-recheck.json) заканчиваются на объектных файлах. Флаги отличаются от опыта с линковкой. Для новых значений заголовка медианы составили **1,23 и 2,09 с** против **4,36 с** при обычной компиляции. В обоих вариантах совпали все 23 пары объектов и зависимостей. Девять записей прямого кеша заняли 8 998 802 байта без округления до блоков диска.

[Общая проверка зависимостей](batch/LIVE.md#по-русски) в отдельном опыте на Ryzen сократила поиск в кеше ещё на 55 мс. В этом режиме входные файлы должны оставаться неизменными между четырьмя командами. Замер заканчивается до линковки.

Отдельные опыты охватывают [все 47 файлов](featurewide/), [перезапуск с другим флагом Qt](featuredates/), [совместную проверку зависимостей](featurebatch/), [сборку программы с линковкой](featurelink/#по-русски) и [параллельную пересборку на 2 и 12 потоках](featureparallel/RESULTS.md#по-русски). В [опыте с CMake и Ninja](featureninja/) проверяем граф зависимостей и пустой повторный запуск. Используем отдельную копию заголовков Qt и неизменяемые в течение замера исходники.

В [пять заранее выбранных изменений](featureholdout/RESULTS.md#по-русски) попала и правка с полным промахом. [Групповой индекс на C++](featureindex/RESULTS.md#по-русски) проверяет 7 533 пути за один проход при попытке восстановления. При [двух одновременных правках](featuremix/#по-русски) удалось сохранить 40 объектов и на двух потоках сократить время с 29,63 до 6,74 с. Отдельно изучаем [файловые зависимости](featureimpact/replay/), [зависимости ассемблера](featureasm/), [проверку его аргументов](featureasmproof/) и [смену пути к файлу](featurepaths/).

[Переключатели функций Qt](features/#русский) требуют отдельных проверок. Макрос, который кажется неиспользованным, может изменить отладочную информацию или вызвать ошибку. Эти проверки в замер не входят.

### Результат на Mac

На arm64 работал GCC 16.2, собранный Apple Clang для генерации кода под Linux x86-64. Контрольная версия использует исходники igcc exp2. Считаем время до записи ассемблера с `-O0 -g`. В каждой ячейке указаны секунды на **четыре последовательные команды**. Для новых значений взяли медиану трёх правок. Первая сборка и возврат измерены по одному разу. У каждого режима своя пара с контрольной сборкой.

| Кеш | С нуля, контроль / опыт | Новая правка заголовка | Возврат заголовка |
|---|---:|---:|---:|
| [С перепроверкой препроцессором](results/mac-recheck.json) | 5,21 / 7,31 | 5,65 / 3,64 | 4,83 / 1,86 |
| [Прямая проверка](results/mac-direct.json) | 4,59 / 4,29 | **5,25 / 1,42** | 4,89 / 0,20 |

При прямой проверке кеш занял 15 751 330 байт по сумме длин файлов. На трёх новых значениях экономия по медианам составила около 73%. Сравнили между собой и оба режима кеша. Совпали все 23 ассемблерных файла и все 23 списка зависимостей. Выводы о скорости чистой сборки по одной паре делать рано. Здесь не измеряли нативную скорость x86, ассемблирование, линковку, IDE или весь проект.

### Когда нельзя возвращать старый результат

[Прошлый опыт с макросами](../../../review/cache/) показал, что один и тот же текст после препроцессора ещё не гарантирует одинаковый объект. Теперь [изменённый GCC](generate.py) отмечает отбрасываемые числовые токены вне директив. В простом ASCII-заголовке, прочитанном один раз, допускаем только положительные десятичные числа прежней длины до 18 цифр. Остальные байты обязаны совпасть.

[Прямой путь](direct.py) заново читает содержимое найденных файлов и [проверяет поиск](lookups.inc), в том числе каталоги и отсутствовавшие файлы. Важно заметить появление более приоритетного заголовка, смену символьной ссылки, исчезновение файла из `__has_include` или появление `.gch`. С `#pragma once` два одинаковых заголовка могут оказаться одним включением даже под разными именами. Неоднозначные случаи отклоняем.

Ранняя версия ошибалась при смене времени системного заголовка с `__TIMESTAMP__`. Флаг `-Werror=date-time` не выдал предупреждения. Теперь сам препроцессор отмечает использование временных макросов, включая имя, собранное оператором `##`. [Проверки на двух компиляторах](probe_regions.py) охватывают также `__has_embed` и `#pragma GCC dependency`.

Эксперимент требует неизменных инструментов, доверенного локального дерева и отсутствия параллельной записи входных файлов во время одной компиляции. Произвольные внешние входы ассемблера, плагины, параллельные генераторы и внешние этапы сборки здесь не покрыты. При сомнении получаем промах или останавливаем опыт. В приватном кеше лежат пути и сгенерированный код. Для очистки достаточно удалить папку опыта.

[Команды для повторения](#reproduce) сначала проверяют отчёты без сборки. Для кросс-компилятора понадобятся Apple Silicon, инструменты командной строки Xcode и библиотеки GMP, MPFR и MPC. Для четырёх входов Qt нужны исходная папка QmlPuppetCommunication, системные заголовки Debian 13 для amd64, Linux UAPI, Qt 6.8.2 Core и Gui, приватные заголовки Core и стандартные заголовки C++ из igcc exp2. Пути задавай абсолютными. Сборки с отладочной информацией важно проверять в одном и том же рабочем каталоге. Перед вторым прогоном перемещаем папку первого опыта в новое место.
