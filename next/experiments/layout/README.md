# A fresh execution profile for the lab3 C++ compiler

Rebuilding the [corrected compiler](../search/) and applying the original BOLT profile made real Qt compiles **0.59–0.88% slower than lab2**. Regenerating the profile for that same binary recovered the loss. The resulting compiler took **2.54–3.93% less time than lab2** in nine configurations. No workload here used a PCH, a persistent parser or a compiler cache.

## What changed

[train](train) uses the exp2 profile to select frequently executed functions in the new binary for LLVM BOLT 19 instrumentation. The instrumented build compiles JsonCpp's reader and [a standard library example](../../tools/standard.cc) with C++20, each at `-O0` and `-O2`. All four objects must match exp2 before merging counters. Qt sources are reserved for evaluation. [optimize](optimize) applies the merged counters to the **uninstrumented** executable, retaining the original block and function ordering algorithms (ext-tsp and cdsort) and cold splitting. 7,589 of 52,345 functions had nonempty profiles.

This changes instruction layout inside `cc1plus`. It leaves the application's optimization flags unchanged. It does not require a new CPU instruction set. The packaged compiler is used for eligible lab work. Ordinary `ig++` continues to use exp2.

| Paired trial | First compiler | Second compiler | Second faster | Median elapsed change by input |
|---|---|---|---:|---:|
| native | Header fix | Fix plus [terminal tree handling](../seen/) | 0/16 | +0.12 to +0.61% |
| prior | Header fix, old profile | Both changes, old profile | 24/32 | −0.30 to +0.03% |
| comparison | Released lab2 | Both changes, old profile | 0/32 | +0.59 to +0.88% |
| refresh | Both changes, old profile | Same binary, refreshed profile | 16/16 | −3.77 to −2.81% |
| lab2 | Released lab2 | Lab3 with refreshed profile | 72/72 | −3.93 to −2.54% |

These experiments do not establish an independent win from the terminal tree change in the combined compiler. The refresh trial isolates the profile change. The final comparison measures their combined effect.

| Final test | Lab2 median, ms | Lab3 median, ms | Median paired change |
|---|---:|---:|---:|
| sdktool main | 1,446.1 | 1,399.1 | −3.25% |
| sdktool main with debug info | 1,677.5 | 1,630.0 | −2.81% |
| findkeyoperation | 1,058.5 | 1,016.8 | −3.93% |
| getoperation | 1,083.7 | 1,041.8 | −3.90% |
| rmdeviceoperation | 1,081.1 | 1,039.2 | −3.89% |
| addkitoperation | 1,395.6 | 1,350.2 | −3.24% |
| Qt Creator lexer | 700.2 | 675.8 | −3.52% |
| Qt Creator Lua messagemanager | 1,814.9 | 1,753.2 | −3.40% |
| QtConcurrent tasks | 2,085.9 | 2,033.5 | −2.54% |

### What the independent rebuild reproduced

The [source archive](../../editor/README.md) built a working Debian package in a new directory. Both packages passed the [functional checks](../../editor/RESULTS.md). Of the 25 installed files, only `cc1plus` and its `build-info` differed. The release checksums identify the uploaded files. A local rebuild may produce different bytes.

| C++ compiler stage | Difference in executable `.text` |
|---|---|
| Before the lab changes | 16 bytes differed in 41,056,640 bytes |
| After adding the lab changes, before BOLT | 449,595 bytes differed at equal offsets in 40,097,312 bytes |
| After BOLT | The main section had 11,550,295 bytes in the original and 11,550,167 in the rebuild |
| After packaging | Each package retained the exact output of its own BOLT run |

Paths to the Clang profile and the ThinLTO cache changed in GCC's `checksum-options`. In the first stage, the only differences in `.rodata` were in GCC's generated 16-byte `executable_checksum`. This does not explain all differences at later stages. Moving a symbol can change addresses in many instructions. The counts measure byte differences at the same offsets, without counting instruction or behavior changes.

[ELF comparison](compare_elf.py) · [Recorded sections](results/repro.json.gz) · Run `python3 -B next/experiments/layout/test_elf.py` to check both package digests and the recorded sections.

### Measurement and replay

The [runner](../seen/separate.py) uses a single GCC 16.2 driver with private `-B` directories of equal length. It alternates AB, BA, BA, AB after an untimed warm-up pair. Names `original` and `leaves` in the raw records identify first and second, respectively. Each elapsed value includes driver and assembly time. The final trial used eight pairs per input on one AMD Ryzen 5 3600. The relative column is the median of ratios within pairs. Object, depfile, exit status and diagnostics are compared with exp2 in the same working tree **after** timing. The results describe isolated translation units. They do not predict the speed of a full build or a parser session.

Run `python3 -B next/experiments/layout/verify_layout.py` from the repository for offline verification. To regenerate the profile in a private Debian 13 toolchain environment, use the pre-BOLT compiler directory from [the lab3 build](../../editor/rebuild), a freshly extracted matching source archive and new output directories. The instrumenter needed about 6 GiB of available memory on this machine. The published source archive includes the measured profile so that rebuilding does not require instrumentation.

```sh
bash next/experiments/layout/train "$combined" "$bundle" "$training"
bash next/experiments/layout/optimize "$combined" "$training/cpp.fdata" "$new" default
python3 -B next/experiments/seen/separate.py "$old/cc1plus" "$new/cc1plus" \
  "$creator_archive" "$qt_tasks" result.json.gz --rounds 8
```

## По-русски

**Компилятор lab3 потратил на 2,54–3,93% меньше времени, чем lab2.** Здесь восемь разных исходников и девять режимов. Один файл собрали и с отладочной информацией, и без неё. Восемь повторов каждого сравнения дали 72 пары. В каждой выиграл новый вариант.

Мы заново измерили, какие функции компилятора часто вызывают друг друга, и передали эти данные BOLT. Он переупорядочил машинный код самого компилятора. Для сбора данных использовали JsonCpp и пример со стандартной библиотекой. Для проверки взяли Qt Creator и QtConcurrent. Флаги пользовательского проекта остались прежними.

Первые три строки таблицы показывают, почему важна проверка собранного компилятора. Изменение обхода дерева в составе новой версии само по себе убедительной прибавки не дало. Со старым профилем комбинированная сборка проиграла lab2 во всех 32 парах. Отдельный опыт с одним исполняемым файлом и двумя профилями показал, откуда взялось ускорение.

Здесь измерена отдельная компиляция с ассемблированием. Повторного использования разбора, кеша и PCH нет. Время полной сборки, линковки приложения и серии правок измеряется [отдельно](../../editor/).

### Что получилось при сборке из архива

Из архива исходников в другой папке собрали рабочий пакет Debian. Оба пакета прошли [проверки](../../editor/RESULTS.md#по-русски). Из 25 установочных файлов отличаются два, `cc1plus` и его `build-info`. Контрольными суммами релиза можно проверить скачанные файлы. Повторная сборка может дать другие суммы.

До добавления изменений lab3 в секции кода `.text` различались 16 байт из 41 056 640. С изменениями lab3 до оптимизации BOLT отличались уже 449 595 байт из 40 097 312. После BOLT длина основной секции кода оказалась 11 550 295 и 11 550 167 байт. Упаковка в `.deb` в обоих случаях оставила компилятор побайтно таким, каким его выдал BOLT.

В `checksum-options` GCC поменялись пути к профилю Clang и кешу ThinLTO. На первой стадии в `.rodata` различалось только записанное GCC поле `executable_checksum` длиной 16 байт. Причину всех последующих различий пока не установили. Сравнение идёт по одинаковым смещениям. Даже сдвиг одного символа может изменить адреса во многих инструкциях, поэтому из числа байтов нельзя вывести число изменений в поведении.

[Код сравнения ELF](compare_elf.py) · [Результаты](results/repro.json.gz) · Проверка из корня репозитория выполняется командой `python3 -B next/experiments/layout/test_elf.py`.
