# Rebuilding a Qt Creator library after the same edit with three caches

**The selective index took 1.86 s to rebuild an edited C++ function and a changed shared Qt header at `-j2`. Ccache needed 6.62 s and GCC alone needed 29.65 s.** One object differed. With three different objects, the times were 5.16 s, 10.16 s and 29.64 s. This experiment needs a frozen 47-object Qt fixture. The public [edits driver](../../editcache/) uses ccache and cannot select this index.

[По-русски](#по-русски) · [Raw timing counters](results.json) · [Cost of recording](seed.json) · [Check the numbers](measurements.py)

### Two jobs, three objects changed

~~~text
GCC          ██████████████████████████████   29.64 s
ccache       ██████████                       10.16 s
Index        █████                             5.16 s
Index + cc   ██████                            5.65 s
~~~

Each line starts at zero. Times include the work done for that rebuild through relinking the test executable.

### Measured rebuild times in seconds

| Qt switch | Jobs | Objects changed | Hits in each cache | GCC | ccache | Index | Index + ccache | Speedup vs GCC | vs ccache |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| datestring + C++ | 2 | 3 | 42 | 29.641 | 10.164 | 5.162 | 5.647 | 5.74× | 1.97× |
| filesystemwatcher + C++ | 2 | 1 | 46 | 29.649 | 6.618 | 1.864 | 2.046 | 15.90× | 3.55× |
| datestring + C++ | 12 | 3 | 42 | 9.491 | 5.004 | 3.895 | 4.127 | 2.44× | 1.28× |
| filesystemwatcher + C++ | 12 | 1 | 46 | 9.511 | 2.995 | 1.757 | 1.960 | 5.41× | 1.70× |
| permissions + C++ | 12 | 1 | 40 | 9.493 | 5.236 | 4.187 | 4.291 | 2.27× | 1.25× |
| filesystemwatcher alone | 12 | **0** | 47 | 9.573 | 1.844 | 0.593 | 0.578 | 16.16× | 3.11× |

The first five rows include a real edit of `TokenCommand::tokenNumber`. Its observed result changes from 29 to 36. The last row has **no object changes** and is a separate control. A single C++ save without a shared-header edit ordinarily schedules one compilation. None of these comparisons estimates that case.

For every edit Ninja scheduled 47 compilations plus the archive and link. Ccache 4.11.2 returned its hits after preprocessing. The [index](../featurevisits/) used recorded reads of the affected macro and [checked inputs and commands concurrently](../featurepipeline/). It restored the same **count** of objects. Passing its misses through ccache produced no additional hits on this set and usually cost time. No measured mode was given the answer or a previous build of the edited variant.

### Setup, checks and limitations

* The 12-job recording path cost 12.293 s compared with 9.528 s for a normal build. This adds 10.716 s of traced compilation, 0.093 s of sealing, 0.969 s of index construction and 0.514 s of preparation. The independently timed 0.684 s older index is unused. Both worker counts reuse the same 12-job recording. The **2.765 s extra** is outside the warm table. It is the sum of these stages and excludes fixture preparation, validation controls and test harness work.
* Each ccache series started empty. Its 12-job cold and all-direct control builds took 10.798 and 0.452 s. At two jobs they took 35.243 and 0.597 s. Copying the pre-edit cache to a private writable location for each independent measurement is outside the timer. Every rebuilt object, dependency file, archive member, final binary and program result is compared with the control. The next Ninja invocation must have no work. A separate per-command implementation checks the restored entries.
* This was one Ryzen 5 3600 with Debian amd64, GCC 16.2, Qt 6.8.2, the QmlPuppetCommunication sources from Qt Creator 16.0.1, GNU C++20, `-O0 -g`, GNU ar and mold. No PCH, unity build or persistent compiler. We used two rounds in opposite orders and report medians and paired ratios. There is no claim of significance or performance across projects.
* The prototype relies on an externally frozen, trusted directory, pinned tools and negative lookups. Changes outside the experiment, such as adding a header earlier on the include path, must invalidate the snapshot. Do not use the launcher in an uncontrolled build.

The four-entry lists in [results.json](results.json) are elapsed time, preparation, lookup and hits, except `ccache`, `cold` and `warm` which use elapsed time, direct hits, preprocessed hits and misses. `fallback` has only the three counts for residual compilations. `detail` has image, build plan, lookup and total verification times. Units are nanoseconds. Parallel checks overlap.

### Reproduce

Use the private [CMake fixture](../featureninja/) and the [featuremix seed recipe](../featuremix/#reproduce-on-the-frozen-debian-fixture) with its native helpers. Choose a fresh directory. Before making the seed for this comparison, compile the test launcher below and replace `--launcher` in the **seed recipe** with `--launcher /work/helpers/compare`. The same executable must handle all four arms. Use `--jobs 12` or `--jobs 2` for **the comparison**, with the original seed and the trusted SHA-256 of its verified `mix.json` in `pin`. Install ccache 4.11.2 in the isolated Debian tree. Create `/work/helpers/images` as in the [parallel setup](../featurepipeline/#reproduce).

~~~sh
r=next/experiments/regions
python3 -B -Werror -m unittest discover -s "$r/featurecompare"
python3 -B -Werror "$r/featurecompare/measurements.py"
cc -std=gnu17 -O2 -Wall -Wextra -Werror "$r/featurecompare/launcher.c" -o /work/helpers/compare -lcrypto
# Create the verified featuremix seed with /work/helpers/compare here.
cxx=/usr/lib/igcc/toolchains/16/bin/g++
trace=/work/feature1/cxx
set -- datestring-token filesystemwatcher-token permissions-token filesystemwatcher
python3 -B "$r/featurecompare/compare.py" "$cxx" "$trace" /work/regions-qt "$out" \
  --private /work/qthdr1/root --autogen /work/feature-auto1 --launcher /work/helpers/compare \
  --checker /work/helpers/inputs --group-checker /work/helpers/groups \
  --images /work/helpers/images --output "$out/compare.json" --layered \
  --frozen --jobs 12 --pairs 2 --edits "$@" --seed "$pin"
python3 -B "$r/featurecompare/verify_compare.py" "$out/compare.json" "$out/mix.json" \
  /work/helpers/inputs /work/helpers/groups /work/helpers/images /work/helpers/compare \
  --jobs 12 --pairs 2 --edits "$@" --seed "$pin" --layered
~~~

For two workers use `set -- datestring-token filesystemwatcher-token` and `--jobs 2` in both comparison commands. Each report has a new filename. Keep the cache copies and raw reports private. The public checker can only recalculate the arithmetic. It needs no Qt installation or private data.

## По-русски

**После правки общего заголовка на двух потоках наш индекс в этой серии сработал в 1,97–3,55 раза быстрее обычного ccache.** Состав сборки и команды CMake одинаковы. В пяти строках таблицы кроме настройки Qt изменили функцию C++. Программа стала возвращать 36 вместо 29. Последняя строка отдельно показывает изменение, после которого все объектные файлы остались прежними.

Оба способа повторного использования нашли одинаковое число объектов. Например, для `datestring` вернули 42 файла из 47, хотя изменились только три. Два остальных компилировали с запасом. Ccache повторно запустил препроцессор. Наш вариант проверил записанные обращения к макросам, команды и файлы. Когда на промахах индекса дополнительно запускали ccache, в этой серии он ничего больше не нашёл.

Время в таблице включает создание библиотеки и линковку. Замеры сделаны дважды с обратным порядком запуска. Первый проход с записью и подготовкой индекса занял на 2,76 с больше обычного при 12 задачах. Для серии на двух потоках использован тот же снимок. Отдельно проверили объекты, файлы зависимостей, библиотеку, исполняемый файл, поведение программы и повторный холостой запуск Ninja.

Это проверка конкретной библиотеки из 47 объектов, где меняется общий заголовок. Обычная правка одного `.cpp` не заставляет Ninja запускать все 47 компиляций. Эксперимент требует зафиксированного дерева файлов и точных флагов сборки. В [отдельном драйвере для пересборок](../../editcache/#по-русски) работает ccache. Результаты для индекса на него переносить нельзя.
