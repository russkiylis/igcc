# Let GCC delay a collection when memory is available

**The trial compiled 14 Qt Creator files in 23.29 s instead of 25.89 s.** With 12 jobs, the difference was 10.05% of elapsed time. The sampled peak of anonymous memory across the compiler processes rose by 632 MiB in a separate pass. Only the optional pilot3 C++ frontend enables this policy. [По-русски](#по-русски)

Both images are native C++ compilers derived from GCC 16.2 on Linux x86-64. They share the [folding change](../../foldreuse/) and the same build recipe. The trial changes how `ggc_collect` in `gcc/ggc-page.cc` handles an automatic collection that is already due. The availability check lives in `gcc/ggc-common.cc`. The modified code runs inside `cc1plus`. Both images start with the same `ggc-min-heapsize=262144` and `ggc-min-expand=100`. There is no change to the program's allocator.

## How much did that save?

Each row uses two fresh builds per compiler, first control then trial, then the reverse. The times are medians. These are complete object compilations of unmodified C++ files in Qt Creator 16.0.1's Lua bindings, with headers and templates. There is no object cache, PCH, unity build or preserved compiler state. Code generation, assembly and dependency output count. Linking, preparation of the generated moc input and separate measurements of memory and GCC's time report are outside the clock.

| Source set | Jobs | Visible cgroup limits | Control | Trial | Sum of CPU seconds | Largest process MiB |
|---|---:|---|---:|---:|---:|---:|
| [Four heavy files](heavy.json) | 4 | No | 22.966 s | 22.736 s | 59.932 → 59.798 | 2,090 → 2,089 |
| [Same four files](visible.json) | 4 | Yes | 22.611 s | 20.681 s | 59.835 → 54.367 | 2,090 → 2,515 |
| [All 14 files](parallel.json) | 12 | Yes | 25.889 s | 23.288 s | 127.602 → 118.998 | 2,090 → 2,515 |

The four files were `settings.cpp`, `gui.cpp`, `utils.cpp` and `texteditor.cpp`. Without the memory data, the trial retained the ordinary collection schedule. We treat the first row as a negative control. The last row includes the four files, so it is a broader workload with some overlap. Individual 12-job results were 25.933 → 23.484 s and 25.845 → 23.092 s. All object and dependency bytes, exit status and diagnostics matched across the two images. The 14-file run also checked the installed igcc 0.5.0 exp2 compiler on each input.

The [sampler](../capacity.py) polls the anonymous RSS of live `cc1plus` children about every 20 ms. The 12-job control reached 5.759 GiB and the trial reached 6.376 GiB. This is an estimate of simultaneous usage. It can miss short peaks and excludes other processes, the filesystem cache and shared file mappings. The largest process in the table is a different measurement, taken in the timed runs.

## Installed compiler vs pilot3

The [packaged comparison](pilot3.json) uses the installed igcc 0.5.0 exp2 as the control. The candidate includes the folding change, this collection policy and its own BOLT profile. All three differences count in this comparison. The 14 files took **25.035 → 22.729 s** with 12 jobs, saving **9.21%**. CPU time fell from 125.545 to 116.170 s. The largest compiler process grew from 2,089 to 2,519 MiB. In separate passes, the peak of simultaneous anonymous RSS grew from 5.783 to 6.264 GiB, about 492 MiB extra.

[Compare with a linked Qt library](../../leafpilot/results/) or [try the package](../../leafpilot/addon/). The control here differs from the one in the first table. Do not add the two percentages.

## How the compiler decides

The [generator](generate.py) verifies its GCC inputs and reuses the exp2 code that walks a cgroup v2 path. The [budget check](budget.inc) takes the smaller of Linux `MemAvailable` and the remaining bytes below each visible finite `memory.high` and `memory.max` limit. It subtracts `memory.current` in the same group. The check uses all charged pages, including filesystem cache.

* Leave 1,536 MiB plus 512 MiB per logical CPU online. For the 12-thread host that is 7,680 MiB.
* A positive check buys up to 128 MiB of further growth in GCC's allocation counter before another probe. A normally due collection at or above 3 GiB can no longer be delayed. Neither number limits the total size of the compiler process.
* Keep explicit GGC settings, forced collections, active plugins, checking mode, nested contexts, a previous page reclaim failure and finite process resource limits on the ordinary path. Missing or malformed resource data also disables deferral. The [model tests](model.cc) include a constrained parent, partial data, overflow and reset after a sweep.
* A snapshot cannot reserve memory. Concurrent workers may all observe the same free space. Memory pressure can change before the next probe. This remains a reason to test a mix of workloads, container limits and job counts before considering a default.

The positive test used a 23 GiB high watermark and 26 GiB hard limit. The isolated process could see just its scope's three read-only numbers at the cgroup root. All ancestors were checked for unlimited values first. No host cgroup directory was exposed. A second run hid that view. A third used a 7 GiB high watermark and 8 GiB hard limit for the test process group.

### Did the guard actually run?

On `gui.cpp` the control reported 920 ms of garbage collection. With sufficient room, there was no collection row for the trial. Specifying `--param=ggc-min-heapsize=262144` restored it at 920 ms. Reports were separate compilations. GCC 16.2 prints a single wall-time column for each phase, rounded to hundredths of a second, and can omit very small entries. Zero in the JSON means no displayed time. A plugin that counts callbacks changes the conditions of this experiment, which is why the ordinary runs use `-ftime-report`.

The [controls](controls.json) reran this file. With the limits hidden, the compiler reported 930 ms. The smaller group reported 920 ms. With ample room, an explicit expansion factor of 100% and `-fchecking=1` each restored 920 ms, and an 8 GiB address space limit produced 950 ms. With a plugin listening, each compiler delivered two collection events. These runs also compared the produced object and dependency files with the installed compiler.

## Checks and reproduction

Run these commands in this directory. The first group needs Python and a C++17 compiler and verifies the stored measurements. To test the ancestor walker as well, set `IGCC_DEFER_SOURCE` to the exp2 source tree in the [private build](../../../lab/). The optional sanitizer flag uses the local C++ toolchain.

~~~sh
python3 -B -Werror test_defer.py
python3 -B -Werror measurements.py
IGCC_DEFER_SOURCE="$work/src-igcc" IGCC_DEFER_SANITIZE=1 python3 -B -Werror test_defer.py
~~~

For fresh trials use a separate output area, the same native object tree and a verified Qt Creator source archive. Select the memory view in the test environment before starting the command. Use the hidden view for `heavy` and the three visible counters for the other timed runs. Keep both images in the same environment. The JSON report is written only after all requested checks pass.

~~~sh
JOBS=12 bash build "$work" "$out/base" base
JOBS=12 bash build "$work" "$out/trial" trial
python3 -B compare.py "$work" "$archive" "$out/base" "$out/trial" "$out/heavy.json" \
  --cases settings gui utils texteditor --jobs 4 --rounds 2
python3 -B compare.py "$work" "$archive" "$out/base" "$out/trial" "$out/visible.json" \
  --cases settings gui utils texteditor --jobs 4 --rounds 2 --gc gui
python3 -B compare.py "$work" "$archive" "$out/base" "$out/trial" "$out/parallel.json" \
  --jobs 12 --rounds 2 --capacity --gc gui --stock
python3 -B controls.py "$work" "$archive" "$out/base" "$out/trial" "$out/control-$view.json" "$view"
~~~

Run the final command separately for each of `hidden`, `limited` and `visible` with the matching resource configuration. A fresh compiler build may have different binary hashes. The offline verifier pins the two images in the published experiment.

## По-русски

**На 14 тяжёлых файлах из Qt Creator время чистой компиляции сократилось с 25,89 до 23,29 с при `-j12`.** Сборка объектов заняла на 10,05% меньше времени. Наибольший наблюдаемый суммарный расход анонимной памяти компиляторов вырос примерно на 632 МиБ. Самый большой процесс занял 2 515 вместо 2 090 МиБ.

GCC хранит в памяти деревья выражений и другие данные компиляции. Время от времени он обходит их, чтобы найти ненужные объекты. В новом варианте `cc1plus` перед таким обходом проверяет, сколько памяти осталось машине и самой группе процессов. Если запас достаточный, GCC может отложить обход ещё на 128 МиБ роста. При нехватке данных, активном плагине, принудительной очистке и явных настройках действует старый порядок. На компьютере с 12 аппаратными потоками проверка требует запаса в 7,5 ГиБ.

Мы сравнили два компилятора с одинаковыми исходными параметрами. В первом опыте изоляция скрывала лимиты памяти, и GCC оставил прежнюю частоту очистки. После того как стали видны три числовых показателя памяти, те же четыре файла собрали за 20,68 вместо 22,61 с. На `gui.cpp` из отчёта пропала строка очистки, занимавшая 0,92 с. Явно указали прежний порог и снова получили 0,92 с. На всех 14 файлах проверили совпадение объектов и зависимостей с установленным exp2.

Время включает создание объектных файлов и зависимостей без PCH и кеша. Линковка не измерялась. Обе пары запусков на одном ПК дали выигрыш. Другие проекты, ограничения памяти и число процессов могут изменить результат. Несколько компиляторов могут одновременно увидеть один и тот же запас памяти. В основном пакете порядок очистки остался прежним.

Для [отдельного дополнения pilot3](pilot3.json) взяли другой контроль, установленный igcc 0.5.0 exp2. В дополнении вместе работают ускоренная свёртка выражений, отложенная очистка и своя оптимизация BOLT. На тех же 14 файлах получили **22,729 с вместо 25,035 с**. Экономия составила **9,21%**. Суммарный пик анонимной памяти процессов компилятора при отдельном замере вырос примерно на 492 МиБ. Время [сборки библиотеки с линковкой](../../leafpilot/results/#по-русски) сократилось меньше. Складывать эти проценты с результатами первого опыта нельзя.
