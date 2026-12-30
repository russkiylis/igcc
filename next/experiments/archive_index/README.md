# Rebuilding a Qt static library after a source edit

**On one Qt Creator target, 16 edits with lab6 took 11.23 s using GNU ar and ranlib, or 7.41 s with igcc-archive. That saved 34% of the total turnaround on Ryzen.** [Try the Debian 13 amd64 add-on](debian/) · [C++ source](../../../compiler/experimental/archive.cc) · [По-русски](#по-русски)

![Time for 16 Qt Creator edits including the final link, Ryzen](linked/archives-en.svg)

### What changes at the archive step

For each source edit in this test Ninja compiles one object, recreates a 47-member static library and relinks a program. The standard CMake rule invokes GNU ar to create the library, then ranlib to build an index of public symbols. A faster rule can save time even if the compiler still takes exactly as long.

The experimental writer reads the ELF sections and symbol names from the objects, computes the final offsets and emits the index and all members in a single new GNU archive. It does not modify a previous library. Its supported inputs are deliberately narrow. Use the [optional CMake integration](debian/) for ordinary local builds. The timed recipe called the same binary in strict mode, so a fallback to GNU ar could not count as a fast result. The packaged CMake wrapper itself was tested separately.

### Just the library

Millisecond medians from four runs in rotating order, excluding compilation and linking. On each machine, the four recipes produced byte-identical **44,053,290-byte** archives. The SHA-256 digests differed between machines. The linked program and archive member order were checked too. Disks and OS file caches were not reset.

| Command | Ryzen, ms | Core i3, ms |
|---|---:|---:|
| GNU ar qc + ranlib | 267.24 | 1,746.11 |
| GNU ar qcsD | 129.12 | 821.94 |
| LLVM ar 19 qcsD | 44.62 | 67.51 |
| igcc-archive --native | **32.59** | **44.33** |

[Raw Ryzen results](results/full.json.gz) · [Core i3](intel/results/index-full.json.gz) · [Commands](index_trial.py)

### Whole edit cycle

Median wall time in seconds on Ryzen across four rotations. Each edit includes the rebuild, archive and final link. The archive column shows the sum of the corresponding Ninja steps within the 16 edits.

| Compiler session and writer | Clean | 16 edits | Of which archive |
|---|---:|---:|---:|
| GNU 16.2 + GNU | 43.42 | 31.89 | 4.95 |
| igcc exp2 + GNU | 28.85 | 22.86 | 4.68 |
| lab6 + GNU | 25.50 | 11.23 | 4.60 |
| lab6 + igcc-archive | 25.48 | 7.41 | 0.79 |

The combined speedup over the first row was **1.70× clean and 4.30× after edits**. Changing only the writer made little difference to a clean build. A separate forward and reverse comparison with the same fast writer for both compilers gave 27.71 s for GNU and 7.41 s for lab6, or **3.74×**. With LLVM ar 19, lab6 took 7.61 s. This small gap is specific to this target and setup.

[Per-run times in milliseconds](linked/milliseconds.json) · [Calculation](timing_summary.py). The full runs were validated on the host. The public table records only four times per run in [execution order](time_writers.py) — clean, all edits, archive steps and edits after the first two. The smaller [pilot](linked/results/pilot.json.gz) also has a complete report.

### Second machine

On a Core i3 the same four rotations gave the following medians. The full reports stayed on that machine. The local verifier checked the schedule, compiler identities, products and program results before printing just the two median times for each row.

| Compiler session and writer | Clean, s | 16 edits, s |
|---|---:|---:|
| GNU 16.2 + GNU | 131.563 | 107.982 |
| igcc exp2 + GNU | 90.173 | 82.673 |
| lab6 + GNU | 78.234 | 46.067 |
| lab6 + igcc-archive | 78.056 | 18.862 |

Compared with the first row the combined result is **1.69× clean and 5.72× across the edits**. Keeping GNU ar on both sides gives **2.34×** for the edits. On this machine the archive step accounts for much of the extra gain.

### Scope

* Qt Creator 16.0.1 QmlPuppetCommunication, Qt 6.8.2, C++20 Debug, two Ninja jobs and mold. One standalone target, 47 C++ library objects plus one probe object. No PCH, unity or object cache. The GNU 16.2 control uses the stock frontend with the same driver and headers as igcc. The [lab6 session](../../angles/) uses `--overlap --angles` and keeps parsers alive between builds.
* [Sixteen distinct edits](changes.json) alternate between two methods. We check the objects, dependencies, order of members, library, linked executable and changed program output. Configuration, inspection and the extra `--check` comparison are outside the timed path. [Runner](time_writers.py) · [Verification](verify_writers.py)
* Check your own Ninja log before installing. Large libraries updated after every change are potential beneficiaries. If the changed source only causes a shared library or an executable to be linked, this tool does nothing for that step.
* [Package verification](debian/results.json) covers 36 small linked builds with GCC 14, GNU 16.2 and ig++ exp2, including response files. Rebuilding the deb and sources independently gave identical bytes. Some ordinary archives still require GNU ar, including archives with objects without symbol tables. [A separate test](../archive_empty/) explores empty objects. Its patch is outside this package.

### Check the saved data

Use Python 3.11 or later from the repository root. The last command can also check the local downloadable files with `--folder "$DOWNLOADS"`.

~~~sh
e=next/experiments/archive_index
python3 -B "$e/verify_index.py"
python3 -B "$e/test_writers.py"
python3 -B "$e/timing_summary.py"
python3 -B "$e/chart.py" --host amd --check
python3 -B "$e/debian/verify.py"
~~~

## По-русски

**На одном компоненте Qt Creator 16 правок с lab6 заняли 11,23 с при обычных GNU ar и ranlib. С igcc-archive получилось 7,41 с. На Ryzen мы сэкономили 34% общего времени.** [Установка на Debian 13 amd64](debian/#по-русски) · [Код на C++](../../../compiler/experimental/archive.cc)

![Время 16 пересборок с линковкой на Ryzen](linked/archives-ru.svg)

### На чём экономим

В нашем примере после каждой правки Ninja компилирует один объектный файл, создаёт заново статическую библиотеку из 47 объектов и линкует программу. По стандартному правилу CMake сначала работает GNU ar, затем ranlib строит индекс символов. Даже если компилятор тратит столько же времени, эту часть можно закончить быстрее.

Программа читает секции ELF и имена символов, вычисляет смещения и за один проход записывает индекс вместе с объектами в новый архив GNU. Предыдущая библиотека ей не нужна. Для обычной сборки есть [дополнение для CMake](debian/#по-русски). При замерах вызывали тот же бинарник напрямую в строгом режиме. Если бы он отказался от какого-то объекта, опыт остановился бы. Саму обвязку из deb проверяли отдельно.

### Только статическая библиотека

Медианы четырёх запусков в миллисекундах с чередованием порядка. Компиляция и линковка в эти числа не входят. На каждом ПК все четыре способа дали побайтово одинаковые архивы размером **44 053 290 байт**. Между двумя ПК контрольные суммы SHA-256 различались. Сверили также порядок объектов и исполняемый файл. Кеш файловой системы между запусками не сбрасывали.

| Команда | Ryzen, мс | Core i3, мс |
|---|---:|---:|
| GNU ar qc + ranlib | 267,24 | 1 746,11 |
| GNU ar qcsD | 129,12 | 821,94 |
| LLVM ar 19 qcsD | 44,62 | 67,51 |
| igcc-archive --native | **32,59** | **44,33** |

[Замеры Ryzen](results/full.json.gz) · [Core i3](intel/results/index-full.json.gz) · [Команды](index_trial.py)

### От правки до новой программы

Медианы четырёх серий в секундах на Ryzen. Время каждой правки включает сборку, создание архива и линковку. Последний столбец показывает, сколько из этого времени заняло создание статических библиотек по журналу Ninja.

| Компилятор и архиватор | С нуля | 16 правок | Из них на архив |
|---|---:|---:|---:|
| GNU 16.2 + GNU | 43,42 | 31,89 | 4,95 |
| igcc exp2 + GNU | 28,85 | 22,86 | 4,68 |
| lab6 + GNU | 25,50 | 11,23 | 4,60 |
| lab6 + igcc-archive | 25,48 | 7,41 | 0,79 |

Относительно первой строки получили **1,70× с нуля и 4,30× после правок**. Замена одного только архиватора почти не повлияла на чистую сборку. В отдельном сравнении с прямым и обратным порядком запуска мы дали обоим компиляторам один и тот же быстрый архиватор. На 16 правках GNU потратил 27,71 с, lab6 потратил 7,41 с. Получили **3,74×**. Если использовать LLVM ar 19, у lab6 выходит 7,61 с. Такая небольшая разница относится к этому компоненту и этим условиям.

[Время каждого запуска в миллисекундах](linked/milliseconds.json) · [Расчёт](timing_summary.py). Полные отчёты проверены на самом стенде. В публичной таблице для каждого запуска в [порядке эксперимента](time_writers.py) сохранены четыре числа — чистая сборка, все правки, создание архивов и правки после первых двух. Для [короткого опыта](linked/results/pilot.json.gz) есть и подробный отчёт.

### Второй компьютер

На Core i3 те же четыре серии дали следующие медианы. Полные отчёты остались на компьютере. Перед выдачей двух чисел для каждой строки мы проверили на месте порядок замеров, версии и хеши компиляторов, файлы сборки и результаты запуска программы.

| Компилятор и архиватор | С нуля, с | 16 правок, с |
|---|---:|---:|
| GNU 16.2 + GNU | 131,563 | 107,982 |
| igcc exp2 + GNU | 90,173 | 82,673 |
| lab6 + GNU | 78,234 | 46,067 |
| lab6 + igcc-archive | 78,056 | 18,862 |

По сравнению с первой строкой получили **1,69× с нуля и 5,72× на серии правок**. Если обеим сторонам оставить GNU ar, на правках получается **2,34×**. Существенную часть дополнительного выигрыша на этой машине даёт создание архива.

### Условия и границы

* Один компонент Qt Creator 16.0.1 QmlPuppetCommunication, Qt 6.8.2, C++20 Debug, две параллельные задачи Ninja, mold. Всего 47 объектных файлов в библиотеке и один в проверочной программе. Без PCH, unity и кеша объектов. Для GNU 16.2 взяли исходный фронтенд GCC с тем же драйвером и заголовками, что у igcc. [Сеанс lab6](../../angles/#по-русски) работает с `--overlap --angles` и сохраняет состояние парсеров между сборками.
* [Шестнадцать разных правок](changes.json) поочерёдно меняют два метода. Сверяем объекты, зависимости, порядок файлов, библиотеку, исполняемый файл и изменившийся ответ программы. Настройка проекта, сверка и дополнительная сборка с `--check` в замер не входят. [Запуск](time_writers.py) · [Проверка](verify_writers.py)
* Перед установкой посмотри в свой лог Ninja. Больше всего пользы можно ожидать на больших статических библиотеках, которые приходится создавать заново после каждой правки. Если после компиляции меняется только динамическая библиотека или исполняемый файл, ускорять здесь нечего.
* [Проверка пакета](debian/results.json) включает 36 небольших сборок с линковкой на GCC 14, GNU 16.2 и ig++ exp2, в том числе с файлами аргументов. При независимой пересборке пакет и архив исходников совпали побайтно. Некоторые библиотеки пока требуют GNU ar. В частности, это библиотеки с объектами без таблицы символов. [Опыт с пустыми объектами](../archive_empty/#по-русски) ведём отдельно, эта правка в пакет не входит.

[Команды проверки данных](#check-the-saved-data) запускай из корня репозитория с Python 3.11 или новее. К последней команде можно добавить `--folder "$DOWNLOADS"` для сверки скачанных файлов.
