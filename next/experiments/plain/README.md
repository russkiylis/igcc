# Keeping ordinary C++ compilation fast

A separate GCC 16.2 build with the exp2 execution profile and BOLT's `--lite` mode finished **40 of 40 additional pairs faster** than the published exp2. Median elapsed time fell by **0.94%** on those five inputs. In the same experiment, invoking the lab3 compiler for each source file without a live session cost an extra **4.06%**. Keeping a separate path for normal CMake commands matters. [По-русски](#по-русски)

These are single-file results on one amd64 system. A linked application, a session that keeps a parser alive and a build on thousands of sources have different costs. The experiment changes no installed packages.

| Source | exp2 (ms) | Previous profile (ms) | Fresh profile (ms) | lab3 without reuse (ms) |
|---|---:|---:|---:|---:|
| Qt Creator lexer | 652.3 | 646.8 | 651.4 | 680.9 |
| sdktool main | 1361.5 | 1349.4 | 1357.1 | 1404.4 |
| Qt Creator messagemanager | 1709.3 | 1692.4 | 1701.6 | 1762.8 |
| QtConcurrent | 1990.5 | 1974.0 | 1981.7 | 2037.9 |
| sdktool addkitoperation | 1314.1 | 1302.3 | 1310.1 | 1358.2 |
| sdktool findkeyoperation | 981.4 | 972.0 | 978.7 | 1023.4 |
| sdktool getoperation | 1006.3 | 997.0 | 1003.8 | 1047.9 |
| sdktool rmdeviceoperation | 1003.6 | 994.0 | 1001.2 | 1044.6 |
| sdktool main with debug information | 1597.1 | 1582.7 | 1591.5 | 1639.7 |

## What changed

* **exp2** and **lab3** use the C++ compilers from the two public Debian packages. The lab3 engine is usually called by the session tool. Here we deliberately gave it no shared parser.
* **Previous** and **fresh** start with exactly the same rebuilt ordinary compiler before BOLT, with no session hooks. Both use the same [BOLT options](../layout/optimize). Previous uses the released exp2 profile. Fresh uses a [new profile](../layout/train) of the hot functions on JsonCpp and a C++20 input at two optimization levels. The fresh one lost to the previous one by 0.59% in the first set and 0.64% on the additional inputs.
* Only the comparison **between the two middle columns** isolates the profile. Rebuilding the compiler can change its machine code. The difference to exp2 cannot be attributed entirely to a single BOLT option.

One driver, four equal-length `-B` selections, one job, no live compiler, PCH or object cache. Each timed invocation produces an object file. An untimed warm-up precedes four rounds for each of the first four inputs and eight for each of the last five. Each side appears equally often in each position and after each other side within a round. The table shows medians of elapsed times, while percentage changes use medians of paired ratios. The additional inputs are other workloads from the same Qt corpus. One is the same file with different debug options.

After timing, the four configurations and the unmodified driver agreed on all nine sets of object bytes, dependencies, exit codes and diagnostics. [Raw records and hashes](results/)

## Repeat

Check the data offline from this directory with Python 3.10 or newer.

```sh
python3 -B test_plain.py
python3 -B verify_plain.py
```

With a [prepared compiler](../../lab/prepare), the exp2 source archive extracted into `$bundle`, the lab3 package extracted into `$lab3` and the inputs from the [layout comparison](../layout/), run in a private Debian 13 amd64 directory.

```sh
bash build "$work/native" "$bundle" "$work/plain"
python3 -B time_plain.py "$work/plain" "$lab3" "$creator_archive" "$qt_task_source" "$work/screen.json.gz" --kind screen --rounds 4
python3 -B time_plain.py "$work/plain" "$lab3" "$creator_archive" "$qt_task_source" "$work/holdout.json.gz" --kind holdout --rounds 8
```

## По-русски

В этом опыте каждый файл компилировался с нуля. Ни сессии, ни PCH, ни кеша объектов. Важно было выяснить, можно ли ускорить обычную команду `ig++`, если проект вообще не использует `igcc-lab`.

Из одной сборки обычного GCC 16.2 до обработки BOLT получили два варианта. Первый использует прежние сведения о том, какие функции вызываются чаще. Для второго заново собрали эти данные на двух небольших исходниках. Только между этими версиями меняется исключительно профиль. В сравнении с выпущенным exp2 есть ещё различия самой сборки и режима BOLT.

* На четырёх первых входах вариант с прежним профилем сэкономил 0,88% времени, выиграв 16 пар из 16.
* На следующих пяти входах он сэкономил 0,94% и выиграл 40 пар из 40. Процессорное время сократилось на 0,93%. У заново измеренного профиля выигрыш относительно exp2 составил 0,28%.
* Компилятор из lab3 без повторного использования разбора потратил на второй серии на 4,06% больше времени, чем exp2. В обычном режиме он не подменяет `ig++`.

В таблице выше указаны медианы в миллисекундах. Проценты рассчитаны по отношениям внутри пар. Порядок вариантов менялся, первый прогрев исключён. После замеров во всех девяти случаях сравнили байты объектов, зависимости, результат завершения и сообщения компилятора. Расхождений нет. Измеряли одиночные команды на одном процессоре. Оценивать ускорение полного проекта с линковкой по этой таблице пока рано.
