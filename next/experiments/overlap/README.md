# Start the assembler while GCC is still writing

**A saved edit to `sdktool/main.cpp` took 755 ms to compile instead of 806 ms with debug information.** On a full series of 12 edits with Qt, CMake, library updates and linking, starting the assembler early saved 393 ms (3.4%). The single-file path was active for eight of those edits. [По-русски](#по-русски)

[Assembly transport](pipeline.py) · [Full-build runner](app_overlap.py) · [Verify measurements](verify_stream.py) · [DWARF experiment](../dwarf/)

### Costs for one resumed compilation

A parser had already read the initial includes. Eight timed pairs followed a warm-up pair per input. The two orders alternated in the pattern AB, BA, BA, AB. Both paths used exactly the same lab3 compiler and live parent, the same output directory and identical source bytes in each pair. We compared all of them against a fresh ig++ exp2 compilation after the timed part. Objects, dependency bytes, diagnostics and status matched. [Timings](results/timing.json.gz) · [Pilot](results/pilot.json.gz)

| Source | Serial | Overlap | Paired change | Bytes sent early | Final comparison |
|---|---:|---:|---:|---:|---:|
| main, Debug | 806.07 ms | 755.15 ms | −6.23% | 71% | 0.93 ms |
| main | 608.04 ms | 580.97 ms | −4.45% | 100% | 0.28 ms |
| getoperation | 321.61 ms | 310.15 ms | −3.55% | 100% | 0.11 ms |
| addkitoperation | 573.25 ms | 550.17 ms | −4.04% | 100% | 0.23 ms |
| QtConcurrent tasks | 1012.54 ms | 972.86 ms | −3.92% | 67% | 0.97 ms |

Times and percentages are independent medians. Each of the 40 measured pairs was faster with overlap. “Early” counts bytes passed into the assembler pipe before the controller saw the completion response. The assembler can still have work left. Its driver and child processes together used about 7–12% more CPU time according to `RUSAGE_CHILDREN`. This counter excludes the live compiler and the controller, so it cannot give a total CPU figure for the build.

### Costs in the actual application

| CMake Debug flags | 8 changes in main | All 12 changes | Clean build | Complete session |
|---|---:|---:|---:|---:|
| [`-O0 -g`](results/app-default.json.gz), serial | 8.256 s | 11.394 s | 11.588 s | 23.012 s |
| Overlap | 7.861 s | 11.002 s | 11.595 s | 22.629 s |
| [`-O0 -g0`](results/app-none.json.gz), serial | 6.353 s | 8.505 s | 9.461 s | 18.000 s |
| Overlap | 6.133 s | 8.288 s | 9.457 s | 17.775 s |

Four pairs per setting in the same order pattern. Full sessions include the first build, edits and shutdown. Both sides use the same [DWARF prototype](../dwarf/), ig++ exp2 based on GCC 16.2 and native launcher. The four edits to getoperation used the same serial nested parser in both runs. For each step the test compared object hashes, Ninja dependencies, the static library, executable and application output. Two separate `--check` sessions verified all 58 accelerated compilations ([debug](results/check-default.json.gz), [without symbols](results/check-none.json.gz)). The pilot and verification runs are excluded from the table.

**Important for comparisons.** Both sets of runs above select CMake's Debug configuration. The other [lab3 test without debug info](../../editor/RESULTS.md) uses an empty build type, which also adds `-DQT_NO_DEBUG` to all 25 commands. We [reconfigured the project](flags.py) to confirm the [difference](results/flags.json.gz). Use comparisons within each pair. Do not combine the two baselines.

### What the second process can read

The live parent has a private scratch assembly file. On a single-source request, the controller retains only the prefix already approved by the parent. It feeds flushed bytes to the same driver in assembler mode on standard input and keeps a copy, capped at 192 MiB. After the compiler finishes, it compares the complete file to the stream, including all bytes sent early. An error, changed bytes, timeout or diagnostic prevents publication and the original command can run. The controller never truncates a project file. The largest assembly stream here was 5.49 MiB.

A change to a *different* source can regenerate the initial file directive. The prototype only streams the original file of a single-file parser. No simultaneous request was active at the start of these edits. The extra assembler competes for CPU time on a saturated system. These measurements are for one or two edited files on a Debian 13 Ryzen 5 3600 with two logical CPUs available. Ninja used two jobs, Qt 6.8.2 and mold. PCH, unity and the object cache were off.

### Repeat

Offline, run the three checks from the repository root.

```sh
p=next/experiments/overlap
python3 -B "$p/test_pipeline.py"
python3 -B "$p/test_stream.py"
python3 -B "$p/verify_stream.py"
```

To repeat the timing use the private Debian workspace, the Qt Creator archive, extracted lab3 and `$run/trial` directory from the [DWARF test](../dwarf/#reproduce). Set `qt` to the [QtConcurrent source](../depth/). Use new directories for repeated runs. The image script requires the exact recorded compiler. A relink can change the hash, so verify a new build separately before changing the pin.

```sh
set -eu
p=next/experiments/overlap
python3 -B "$p/time_overlap.py" "$run/lab3/usr/lib/igcc-lab/cxx" "$creator" "$qt" "$run/timing.json.gz" --rounds 8
python3 -B "$p/flags.py" "$creator" "$run/flags.json.gz"
python3 -B "$p/pipe_image.py" "$run/trial" "$run/stream"
for profile in default none; do
  for mode in balanced checked; do
    python3 -B "$p/app_overlap.py" "$creator" "$run/trial" "$run/stream" "$run/$profile-$mode.json.gz" --mode "$mode" --profile "$profile"
  done
done
```

## По-русски

**На компиляции одной правки в `main.cpp` с отладочной информацией удалось сэкономить 51 мс.** После 12 правок с линковкой экономия составила 393 мс. Время всей серии снизилось с 11,394 до 11,002 с. Без отладочной информации получили 8,288 с вместо 8,505 с.

Обычно GCC полностью дописывает ассемблерный текст, а потом ассемблер превращает его в объектный файл. В этой [пробной версии](pipeline.py) второй процесс берёт уже записанные части, пока GCC готовит остальные. В 40 из 40 парных измерений на пяти задачах время уменьшилось на 3,5–6,2% по медианам задач. В трёх случаях к моменту ответа GCC удавалось передать практически весь текст. Его обработка в этот момент ещё могла идти.

Дополнительный процесс требует свободного времени процессора. У драйвера ассемблера и его дочерних процессов затраты процессорного времени выросли примерно на 7–12%. Это частичная оценка. В неё не входят работа продолжающего жить компилятора и управление пересылкой. При полной загрузке машины выигрыш может исчезнуть.

Прототип использует только свой временный файл. После завершения компиляции он сверяет переданное с окончательным текстом до последнего байта. На проверку ушло от 0,11 до 0,97 мс по медианам. В памяти помещается до 192 МиБ потока, самый большой в опыте занял 5,49 МиБ. Любая ошибка, предупреждение или расхождение оставляют работу обычному компилятору. Переключение на соседний исходник может поменять первую строку ассемблерного вывода, поэтому прототип использовал этот путь только для одного файла со своим состоянием.

В полном тесте на sdktool из Qt Creator 16.0.1 по четыре раза чередовали исходный и опытный варианты в каждой конфигурации. Восемь изменений `main.cpp` использовали ускорение. Четыре изменения `getoperation.cpp` в обоих случаях проходили последовательно. Время чистой сборки почти не изменилось. После каждого шага сравнивали объектные файлы, зависимости, библиотеку, исполняемый файл и вывод программы. В двух дополнительных сеансах с `--check` совпали 58 из 58 ускоренных компиляций.

На стенде Debian 13, Ryzen 5 3600, два доступных потока, Ninja с двумя заданиями, Qt 6.8.2 и mold. PCH, unity и кеш объектов отключены. Здесь оба режима используют CMake Debug. В другом опыте lab3 пустой тип сборки с `-g0` добавлял `-DQT_NO_DEBUG` ко всем 25 командам. Это [проверили отдельно](results/flags.json.gz), поэтому сравнивать нужно строки внутри одной пары. [Таблицы](#costs-in-the-actual-application) · [Повторение опыта](#repeat)
