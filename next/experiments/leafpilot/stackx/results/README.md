# Clean C++ builds with changes to register allocation and dataflow

**On 14 Qt Creator files the experimental build took 22.32 seconds compared with 25.18 for igcc exp2.** With a control built from the same sources except for the three changes, the time saved was **2.29% before BOLT and 3.55% after BOLT**. A 47-object build with linking saved **1.22%** against that second control at `-O2 -g`. These changes are not in pilot3.

[По-русски](#по-русски) · [Three code changes](../) · [Recalculate the figures](verify.py)

### Qt Creator Lua bindings

Each run compiled 14 C++ files from Qt Creator 16.0.1 with their headers and the assembler, including dependency output. Each command used `-std=c++20 -O0 -fPIC` without `-g`. MOC generation ran before the clock. Elapsed time covers the worker pool, process launches, reading the outputs and hashing them. CPU time is summed across compiler commands. There was no linked target in this test. The same AMD Ryzen 5 3600 ran all 12-job builds on Debian 13. No PCH, unity build or object cache was active.

| Control | Wall time, s | Time saved | CPU time, s | CPU saved |
| --- | ---: | ---: | ---: | ---: |
| [Before BOLT](untuned.json) | 23.590 → 23.051 | 2.29% | 121.024 → 118.562 | 2.03% |
| [After BOLT](matched.json) | 23.168 → 22.345 | 3.55% | 117.494 → 115.063 | 2.07% |
| [Released exp2](installed.json) | 25.182 → 22.315 | 11.38% | 125.250 → 114.271 | 8.77% |
| [Released pilot3](pilot3.json) | 22.565 → 22.372 | 0.86% | 116.319 → 114.331 | 1.71% |
| [Released pilot3, repeat](repeat.json) | 22.879 → 22.302 | 2.52% | 116.530 → 114.372 | 1.85% |

~~~text
exp2    ████████████████████████████████████████ 25.182 s
stackx  ███████████████████████████████████▌     22.315 s
~~~

Against the **released pilot3** the candidate was faster in **three of four** individual pairs. Savings ranged from −0.02% to 2.88%. Both series used exactly the same two compiler images. The second series ran after the linked tests. This is a small sample on one host.

The first two rows compare compilers built from the same recipe. Both sides include lean expression folding and [the memory check](../../../heap/defer/). Only the candidate has all three backend changes. The second pair uses independent LLVM BOLT training for each compiler. Comparing against release binaries also includes differences in build layout and training. None of these percentages can be added together.

We sampled the sum of anonymous resident memory across active `cc1plus` processes in separate runs. The sampled peak changed from **5,943 to 6,197 MiB** against exp2 and from 6,521 to 6,258 MiB before BOLT. These are approximate peaks of anonymous memory. They exclude other processes and file-backed pages.

### Library and executable

The QmlPuppetCommunication fixture includes 46 Qt Creator sources and a generated MOC file. Ninja built the 47 objects at `-j6`, created the static archive and linked a test program using mold. Configuration, initial generation of inputs, compilation of the fixed consumer, running the program, checks and the no-op rebuild were outside the clock.

| Control | Wall time, s | Time saved | CPU time, s | CPU saved |
| --- | ---: | ---: | ---: | ---: |
| exp2 `-O2 -g` | 14.667 → 14.297 | 2.53% | 77.099 → 76.144 | 1.24% |
| exp2 `-O0 -g` | 11.589 → 11.453 | 1.18% | 64.050 → 63.294 | 1.18% |
| Matched BOLT `-O2 -g` | 14.460 → 14.283 | 1.22% | 76.861 → 76.133 | 0.95% |

### Reading the results

Each row has two clean builds per compiler in opposite orders. Wall and CPU seconds are medians of the two runs on each side. Time saved is one minus the ratio of those medians, using nanoseconds before rounding. A negative result means more time. The [two-file experiment](../) instead looked at an internal switch in one executable with preprocessed sources. The tests answer different questions.

For all 14 files, every measured build had to match the first build’s SHA-256 hashes for both the object and dependency file, with no diagnostics. Only timings and compiler identities are retained here for these runs. The linked test compared object and dependency files, the static archive and its member order, the executable and program output within each comparison. Separate build directories can leave different paths in debug data. No equality across directories is claimed. The [driver tests](../../smoke.py) cover 48 compile-and-link cases (16 dialects and three flag combinations), 32 diagnostic checks, and one threaded CMake project built through both `g++` and `ig++`. These small samples cannot predict a whole-project speedup.

### Reproduction

~~~sh
python3 -B -Werror next/experiments/leafpilot/stackx/results/verify.py
~~~

The Lua data keep nanoseconds for each run in order. Each four-number array in [linked.json](linked.json) holds control elapsed and CPU time, followed by candidate elapsed and CPU time, also in nanoseconds. The verifier checks the expected compiler identities and workload, pair order for Lua and the numeric fields. The linked records retain one SHA-256 for the source list and a second for the consumer object, products and dependency graph within that run. An offline check cannot compare the original object bytes again. Reproducing the measurements requires the source trees, compiler builds and tests on Linux.

Start with the [separate compilers](../#separate-compilers) and set `D`, `work`, `out`, `archive`, `source`, `private` and `autogen` as in the [C++ frontend setup](../../#reproduce-on-debian-amd64). Use fresh output paths. For a direct comparison with [pilot3](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-pilot3), `driver` can also point to its extracted `bin/ig++`. The script checks both the driver and the selected frontend.

~~~sh
driver=/usr/lib/igcc-leafpilot/bin/ig++
python3 -B "$D/compare.py" "$work" "$archive" "$out/base" "$out/trio" \
  "$out/untuned.json" --jobs 12 --rounds 2 --capacity
python3 -B "$D/compare.py" "$work" "$archive" "$out/base" "$out/trio" \
  "$out/matched.json" --jobs 12 --rounds 2 --tuned "$out/kit" --matched
python3 -B "$D/compare.py" "$work" "$archive" "$out/base" "$out/trio" \
  "$out/installed.json" --jobs 12 --rounds 2 --tuned "$out/kit" --capacity
python3 -B "$D/compare.py" "$work" "$archive" "$out/base" "$out/trio" \
  "$out/pilot3.json" --jobs 12 --rounds 2 --tuned "$out/kit" --pilot3 "$driver"
python3 -B "$D/postlink.py" check "$work" "$out/base" "$out/trio" "$out/kit" \
  "$out/qt-exp2-o2" --qt "$source" "$private" "$autogen" --installed --jobs 6 --pairs 2 --opt 2
~~~

For [the second pilot3 series](repeat.json), run the direct comparison again with `repeat.json` as the output. For the other linked comparisons, change `--opt 2` to `--opt 0` or omit `--installed` to use the matching BOLT control. Use a different final directory each time. Newly built compiler hashes can vary across environments.

### Replaying the compiler profiles

Replaying both saved BOLT profiles on the same inputs reproduced the two optimized `cc1plus` executables, their profiles and the manifest byte for byte. This checks the post-link step only. Use the same original exp2 profile and a new destination.

~~~sh
python3 -B "$D/postlink.py" build "$work" "$out/base" "$out/trio" "$profile" \
  "$out/replay" --replay "$out/kit"
cmp "$out/kit/manifest.json" "$out/replay/manifest.json"
for side in base leaf
do
  cmp "$out/kit/$side/libexec/cc1plus" "$out/replay/$side/libexec/cc1plus" || exit 1
  cmp "$out/kit/profiles/$side.fdata" "$out/replay/profiles/$side.fdata" || exit 1
done
~~~

## По-русски

**На 14 файлах Qt Creator опытная версия потратила 22,32 секунды против 25,18 у igcc exp2.** Когда оба компилятора собрали одинаковым способом и меняли только три участка исходного кода, время сократилось на **2,29% до BOLT и на 3,55% после BOLT**. На сборке 47 объектов с линковкой при `-O2 -g` с тем же контролем после BOLT выигрыш составил **1,22%**. Этих изменений в пакете pilot3 ещё нет.

На Debian 13 с Ryzen 5 3600 собрали 14 файлов привязок Lua из Qt Creator 16.0.1 при `-j12`. Флаги включали `-std=c++20 -O0 -fPIC`, без `-g`. До старта подготовили файл MOC. Учтены запуск рабочих процессов, чтение заголовков, компиляция, ассемблирование, запись зависимостей, чтение результатов и вычисление их контрольных сумм. Время CPU суммируется по запускам компилятора. Линковки в этом опыте нет. PCH, объединение исходников и кеш объектов отключены.

| С чем сравнивали | Время, с | Экономия | Время CPU, с | Экономия CPU |
| --- | ---: | ---: | ---: | ---: |
| [До BOLT](untuned.json) | 23,590 → 23,051 | 2,29% | 121,024 → 118,562 | 2,03% |
| [С BOLT](matched.json) | 23,168 → 22,345 | 3,55% | 117,494 → 115,063 | 2,07% |
| [Пакет exp2](installed.json) | 25,182 → 22,315 | 11,38% | 125,250 → 114,271 | 8,77% |
| [Пакет pilot3](pilot3.json) | 22,565 → 22,372 | 0,86% | 116,319 → 114,331 | 1,71% |
| [Пакет pilot3, повтор](repeat.json) | 22,879 → 22,302 | 2,52% | 116,530 → 114,372 | 1,85% |

При прямом сравнении с **выпущенным pilot3** опытная версия выиграла в **трёх из четырёх** пар. Экономия по отдельным парам составила от −0,02% до 2,88%. В обоих опытах использовали те же два бинарных файла компилятора. Второй опыт провели после проверок с линковкой. Это небольшая выборка на одном компьютере.

В первых двух строках сравниваются компиляторы, собранные одинаковым способом. В обоих работают ускорение свёртки выражений и отложенная очистка памяти. В опытном компиляторе добавлены три изменения распределения регистров. Для второй строки обучили BOLT отдельно на каждом варианте. При сравнении с опубликованными пакетами на результат влияет ещё и расположение кода. Проценты из разных строк складывать нельзя.

В отдельных запусках складывали объём анонимной памяти, которую активные процессы `cc1plus` держали в оперативной памяти в момент замера. Пик по выборке для exp2 и опытной версии составил **5 943 и 6 197 МиБ**. До BOLT получили 6 521 и 6 258 МиБ. Файловые страницы и память других процессов сюда не входят.

Повторная оптимизация BOLT с сохранёнными профилями дала побайтно те же два файла `cc1plus`, профили и манифест. Здесь воспроизведён только этап после линковки. Проверка драйверов включала 48 сборок с линковкой, 32 проверки диагностики и один многопоточный проект CMake через оба имени драйвера, `g++` и `ig++`.

### Библиотека с линковкой

В QmlPuppetCommunication замерили создание 47 объектов, архива и исполняемого файла через mold. Конфигурация CMake, подготовка входных файлов и проверка результатов в таймер не входят. Использовали шесть параллельных задач.

| С чем сравнивали | Время, с | Экономия | Время CPU, с | Экономия CPU |
| --- | ---: | ---: | ---: | ---: |
| exp2 `-O2 -g` | 14,667 → 14,297 | 2,53% | 77,099 → 76,144 | 1,24% |
| exp2 `-O0 -g` | 11,589 → 11,453 | 1,18% | 64,050 → 63,294 | 1,18% |
| С BOLT `-O2 -g` | 14,460 → 14,283 | 1,22% | 76,861 → 76,133 | 0,95% |

В каждой строке по два запуска на компилятор с переменой порядка. Экономия рассчитана по отношению медиан без предварительного округления. Минус означает замедление. Объектные файлы и зависимости сверены внутри каждой серии. Отдельные серии запускались в разных каталогах. Сведения для отладчика могут содержать пути. В опыте с линковкой дополнительно проверили архив, порядок его членов, готовую программу и результат её запуска. Отчёты хранят измерения и сводные контрольные суммы. Для повторной проверки байтов нужна новая сборка. Чтобы пересчитать значения, запусти из корня репозитория `python3 -B -Werror next/experiments/leafpilot/stackx/results/verify.py`. На проект из 9 000 файлов эти цифры переносить пока нельзя.
