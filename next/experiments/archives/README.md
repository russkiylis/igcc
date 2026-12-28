# How much time goes into the static library?

**A CMake setting saved 1.49 seconds across 16 linked C++ edits** in [Qt Creator’s sdktool](https://github.com/qt-creator/qt-creator/tree/v16.0.1/src/tools/sdktool). Switching both `ar` and `ranlib` to LLVM 19 cut the total by **15.8%** on this project. Both sides used the same [igcc-lab lab2](../../launch/) and mold. [Try it](../../../docs/QUICKSTART.md#repack-static-libraries-faster) · [Measurements](results/timing.json.gz) · [По-русски ↓](#по-русски)

| Median of four runs | GNU Binutils 2.44 | LLVM 19.1.7 | GNU / LLVM |
|---|---:|---:|---:|
| Initial build with 25 objects | 9.367 s | 9.274 s | 1.01× |
| 16 rebuilds, end to end | 9.434 s | 7.948 s | 1.19× |
| Of which, archive commands | 2.149 s | 0.666 s | 3.23× |
| Of which, final link commands | 0.386 s | 0.382 s | 1.01× |

These rows are separate medians. The archive row already belongs to the end-to-end row. Only the library step got several times faster. A project that builds mostly executables or shared libraries can see a much smaller benefit.

## What we held fixed

- A shared Ryzen 5 3600 running Debian 13 amd64, two CPU threads, Ninja `-j2`, CMake, Qt 6.8.2. No PCH, unity, object cache, LTO or pre-existing compiler session. The filesystem cache can be warm. The [same 25 commands](../../launch/RESULTS.md) use `-O0 -g0`. The benchmark verifies a digest of their arguments after replacing the temporary root.
- Every run begins in a newly configured tree. Order within four pairs was GNU/LLVM, LLVM/GNU, LLVM/GNU, GNU/LLVM. Both tools were selected **during the first configure**. On reconfiguration we observed the LLVM paths in the CMake cache while the generated command still invoked GNU tools. The script checks Ninja's actual commands before timing each run. It keeps the default `ar qc` and `ranlib` recipe.
- Each run includes a cold compiler session and [16 changes in four different C++ files](../watch/source_edits.py). The initial build and every edit produced a new executable. Each edit changed one library object, repacked the static library and relinked sdktool. The timer starts at command launch or Enter and ends at the next prompt. It excludes setup by CMake, edits on disk, validation and quitting the session. We measured 8 initial builds and 128 rebuilds. Every initial build used the shared parser on 17 objects, every edit on one.
- For all 17 states we checked all objects, Ninja dependencies, linked executables and help output. GNU ar read each archive back. Member names, order, sizes and the SHA-256 digest of all 23 members matched. Even the entire archive files matched byte for byte on this machine. Different toolchains can encode archive metadata differently. Keep your existing GCC-compatible tools for LTO until you have checked your configuration.
- End-to-end time uses a monotonic clock. Ninja log intervals are in milliseconds. The archive interval includes removing the previous archive, writing the new one and running the indexer. Results cover the actual program before and after the [specified changes](timing_ar.py). The benchmark leaves other projects and system tools alone.

## Reproduce

Verify the archived experiment without Qt from the repository root using Python 3.11 or newer.

~~~sh
python3 -B next/experiments/archives/verify_ar.py
~~~

For a fresh comparison follow the [lab2 environment instructions](../../launch/RESULTS.md#correctness-checks-and-reproduction), including the pinned Qt Creator archive in `CREATOR`. Install GNU Binutils and LLVM 19 in the same test environment. Use a new output file.

~~~sh
python3 -B next/experiments/archives/timing_ar.py "$CREATOR" archives.json.gz --mode balanced
~~~

## По-русски

**Две настройки CMake сэкономили 1,49 с за 16 правок с линковкой.** В sdktool из Qt Creator 16.0.1 мы выбрали `ar` и `ranlib` из LLVM 19, оставив тот же компилятор lab2 и тот же линковщик mold. Полное время пересборки сократилось на **15,8%**. [Как повторить у себя](../../../docs/QUICKSTART.md#как-ускорить-пересборку-статических-библиотек)

| Медиана четырёх прогонов | GNU Binutils 2.44 | LLVM 19.1.7 | GNU / LLVM |
|---|---:|---:|---:|
| С нуля, 25 объектов | 9,367 с | 9,274 с | 1,01× |
| 16 пересборок целиком | 9,434 с | 7,948 с | 1,19× |
| Из них создание статической библиотеки | 2,149 с | 0,666 с | 3,23× |
| Из них линковка программы | 0,386 с | 0,382 с | 1,01× |

Время создания архива уже входит в полное время. Медиану считали для каждой строки отдельно. Заметнее всего эффект при частой пересборке библиотеки из большого числа объектов. При работе с динамическими библиотеками эффект может отсутствовать.

Стенд — Debian 13 amd64, Ryzen 5 3600, два потока, Ninja `-j2`, Qt 6.8.2, `-O0 -g0`. Без PCH, unity, кеша объектов и LTO. Кеш файловой системы мог оставаться тёплым. Параметры компиляции и порядок [16 правок](../watch/source_edits.py) совпадают с [замером lab2](../../launch/RESULTS.md#по-русски).

Чередовали четыре пары в порядке GNU/LLVM, LLVM/GNU, LLVM/GNU, GNU/LLVM. Итого 8 первоначальных сборок и 128 пересборок. Каждый раз CMake настраивал новую папку. При смене архиватора в старой папке мы видели в кеше LLVM, хотя Ninja продолжал запускать GNU. Поэтому тест проверяет команды Ninja до первого запуска. Используются штатные команды CMake для удаления старой библиотеки, упаковки и создания индекса.

При каждой правке менялся один из 23 объектов библиотеки и происходила повторная линковка. Засекали время от запуска команды или Enter до следующего приглашения. Настройку CMake, запись исходника, контроль результата и выход из сеанса в таймер не включали. Время отдельных команд взяли из журнала Ninja с точностью до миллисекунды.

Для каждой из 17 версий сравнили объекты, зависимости, программу и текст справки. Через GNU ar проверили имена, размеры, порядок и содержимое всех 23 объектов. На этом стенде совпали побайтно и все 17 пар целых архивов. Другие инструменты могут по-разному записывать служебную информацию. Для GCC LTO нужна отдельная проверка.

[Команды для повторения приведены выше](#reproduce). Первый блок проверяет отчёт на Python 3.11 и новее. Для второго нужны [окружение lab2](../../launch/RESULTS.md#по-русски), путь к архиву Qt Creator в переменной `CREATOR`, GNU Binutils и LLVM 19.
