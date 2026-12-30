# Four direct lookups with fresh Qt compilations

[По-русски](#по-русски) · [Debian](results/amd-live.json) · [Mac](results/mac-live.json) · [Commands](#commands)

## Debian 13 amd64, native objects

**Four commands took 4.46% less time per new header edit** by the median
paired ratio. Sharing was faster in all six pairs. The lookup difference
accounts for nearly all the saving. The compiler process changed by just
0.67 ms in the paired comparison. Restoring 311 took 156.29 vs 72.70 ms.
Initial times were 4.689 vs 4.691 s, with no shared checks on that path.

| New header, four sequential commands | Original, ms | Shared, ms | Median paired saving, ms | Median paired shared / original |
|---|---:|---:|---:|---:|
| Dependency checks inside get | 101.01 | 46.16 | 54.88 | 0.457 |
| Complete lookups, including those checks | 115.40 | 60.71 | 54.71 | 0.526 |
| Compiler process on the one miss | 1,073.69 | 1,073.60 | 0.67 | 0.999 |
| Lookups, one compilation, storage and three restores | 1,234.19 | 1,179.58 | 55.03 | 0.955 |

## Mac arm64, Linux assembly

**The four lookups saved a median of 93.83 ms per new header edit** across
six pairs. The combined time also fell in all six pairs. The unchanged
compiler process itself ran faster in five pairs, with a median difference
of 122.50 ms. Its variation makes the total a poor estimate of the savings
from sharing checks alone. Even the initial build times differed while both
modes performed zero dependency inspections during lookup.

| New header, four sequential commands | Original, ms | Shared, ms | Median paired saving, ms | Median paired shared / original |
|---|---:|---:|---:|---:|
| Dependency checks inside get | 157.20 | 62.71 | 93.07 | 0.396 |
| Complete lookups, including those checks | 174.45 | 79.37 | 93.83 | 0.451 |
| Compiler process on the one miss | 1,466.23 | 1,312.23 | 122.50 | 0.920 |
| Lookups, one compilation, storage and three restores | 1,707.11 | 1,451.87 | 214.76 | 0.877 |

The rows overlap. Column medians, paired differences and paired ratios are
computed independently. The two returns to 311 took a median 284.09 ms
with original checks and 130.69 ms with sharing, including restoration.
The two initial builds took 6.49 s and 6.04 s respectively.

## Method

* Each host used the same GCC 16.2 frontends and eight command recipes as
  its [parent trial](../README.md). The Debian run included assembly into
  objects. The Mac run stopped at x86-64 Linux assembly.
  Each series started with a fresh source copy and
  an empty cache at the same absolute location. The runner moved the whole
  directory aside after each series. The order was original, shared, shared,
  original. Each pair compared the same three new settings, 317, 421 and
  597, between an initial 311 and its return. No method-body edits here.
* [live.py](live.py) uses the bytecode of [direct.get and direct.put](../direct.py)
  with a local inspection hook. Both arms finish all four lookups before
  writing outputs or running a compiler. Only the shared arm remembers
  observations across commands. It discards them before the first write
  and starts empty on every edit. A new value misses before inspection on
  the active branch. Each other command inspects its inputs once. A miss
  runs one traced compilation and one original inspection at insertion.
  A late miss or duplicate check aborts the experiment.
* Timings sum lookup and publication intervals. They include the action
  keys, cache reads, output writes, traced fills and entry creation. Input
  edits, independent controls and result comparisons are outside these
  intervals. On each host all 80 fresh controls agreed byte for byte on the
  products and depfiles, including all 28 traced fills. Each report contains
  hashes, counters, decisions and times. It cannot authenticate itself.
* The [frozen-input requirements](README.md#method-and-limits) apply.
  `--frozen` records a promise and cannot stop concurrent writers. Reads
  check ctime for drift. After compilation the selected file may have a
  different ctime alone, as can happen with macOS extended attributes.
  Bytes, mtime, size, file identity, mode, owner and link count must agree.
  This is a constructed three-hit workload. The experiment does not cover
  linking, changing search trees or parallel builds.

## По-русски

### Debian 13 amd64, объектные файлы

**На новой правке заголовка четыре команды заняли на 4,46% меньше времени**
по медиане парных отношений. Общая проверка выиграла во всех шести парах.
Почти всю разницу объясняет ускорение поиска. У самого компилятора
медиана парной разницы составила всего 0,67 мс. На возврат к 311 ушло
156,29 и 72,70 мс. Первая сборка заняла 4,689 и 4,691 с. На этом этапе
общая проверка ещё не используется.

| Новое значение заголовка, четыре команды подряд | Исходный, мс | Общий, мс | Медиана парных разностей, мс | Медиана парных отношений |
|---|---:|---:|---:|---:|
| Проверка зависимостей внутри get | 101,01 | 46,16 | 54,88 | 0,457 |
| Весь поиск с проверкой зависимостей | 115,40 | 60,71 | 54,71 | 0,526 |
| Процесс компилятора при единственном промахе | 1 073,69 | 1 073,60 | 0,67 | 0,999 |
| Весь поиск, одна компиляция, запись и три восстановления | 1 234,19 | 1 179,58 | 55,03 | 0,955 |

### Mac arm64, ассемблер для Linux

**На одной новой правке поиск по четырём командам сэкономил 93,83 мс**
по медиане шести пар. Полное время уменьшилось во всех шести парах.
В пяти парах также быстрее отработал сам компилятор при промахе. Код
компилятора был одинаковым, а медиана разницы составила 122,50 мс.
Из-за этого весь выигрыш в общем времени нельзя приписать общей проверке.
Даже время первой сборки различалось при нуле проверок на этапе поиска.

| Новое значение заголовка, четыре команды подряд | Исходный, мс | Общий, мс | Медиана парных разностей, мс | Медиана парных отношений |
|---|---:|---:|---:|---:|
| Проверка зависимостей внутри get | 157,20 | 62,71 | 93,07 | 0,396 |
| Весь поиск с проверкой зависимостей | 174,45 | 79,37 | 93,83 | 0,451 |
| Процесс компилятора при единственном промахе | 1 466,23 | 1 312,23 | 122,50 | 0,920 |
| Весь поиск, одна компиляция, запись и три восстановления | 1 707,11 | 1 451,87 | 214,76 | 0,877 |

Строки пересекаются. Медианы по столбцам, разности и отношения внутри
пар посчитаны отдельно. Для двух возвратов к 311 медиана с восстановлением
файлов составила 284,09 и 130,69 мс, для двух первых сборок 6,49 и 6,04 с.

### Методика

* На Debian получили объектные файлы, на Mac arm64 — ассемблер для Linux
  x86-64. На каждой машине оба фронтенда GCC 16.2 и восемь команд
  совпадают с её [исходным опытом](../README.md).
  В каждой серии заново копировали исходники и создавали пустой кеш
  по одному и тому же абсолютному пути. После серии переносили каталог
  целиком. Порядок серий — исходная, общая, общая, исходная. В каждой
  прошли 311 → 317 → 421 → 597 → 311. Тела методов в этом опыте не меняли.
* В [live.py](live.py) обе версии исполняют байткод [direct.get и direct.put](../direct.py)
  с локальным выбором функции проверки. Все четыре поиска заканчиваются
  до записи результатов и запуска компилятора. Общие сведения о файлах
  удаляются до первой записи. На каждой правке собираем их заново.
  Активная ветка даёт промах до обхода зависимостей. Остальные три
  команды проверяют зависимости по одному разу. При промахе выполняем
  одну компиляцию с трассировкой и одну исходную проверку при записи
  в кеш. Поздний промах или повторная проверка прерывают опыт.
* В сумму входят расчёт ключей, чтение записей, компиляция при промахе,
  заполнение кеша и запись результатов. Изменение входов, контрольные
  компиляции и сверка файлов в неё не входят. На каждой машине все 80
  свежих сборок побайтно подтвердили результаты и файлы зависимостей, в том числе
  для 28 запусков с трассировкой. Отчёт содержит хеши, счётчики, решения
  и время. Сам по себе он не подтверждает своё происхождение.
* Нужны [неизменные входы](README.ru.md). Флаг `--frozen` фиксирует это
  условие и не блокирует запись. В ходе чтения контролируется и ctime.
  После компиляции у выбранного файла допускается изменение одного ctime
  из-за возможного обновления расширенных атрибутов macOS. Проверяются
  байты, mtime, размер, идентификатор файла, режим, владелец и число ссылок.
  Доля попаданий три из четырёх задана в опыте. Здесь нет замеров
  линковки, изменяемого дерева поиска и параллельной сборки.

## Commands

Run from the repository root with Python 3.11+. Use a new `NEW` under an
existing private directory, outside `QMLCOMM`. The source and header layouts
are described in [the parent instructions](../README.md#reproduce).

Запускай из корня репозитория с Python 3.11 или новее. Для `NEW` укажи
новый путь в существующем приватном каталоге вне `QMLCOMM`.
[Расположение исходников и заголовков](../README.md#reproduce) прежнее.

### Offline tests / Автономная проверка

The archive check pins each report, verifies the host's driver and frontend
hashes, sources, commands and depfiles against the parent direct run and
recomputes the paired statistics. Debug information can include the working
directory, which differed between the live and parent runs.

Для каждого отчёта проверяются его хеш, совпадение образов компилятора,
исходников, команд и файлов зависимостей с исходным прямым опытом.
Парные показатели вычисляются заново. Рабочие каталоги двух опытов
различались, и их пути могут входить в отладочную информацию.

~~~sh
b=next/experiments/regions/batch
python3 -B -Werror -m unittest discover -s "$b"
python3 -B "$b/verify_live.py" --archives
~~~

### Mac → Linux assembly / Ассемблер

~~~sh
b=next/experiments/regions/batch
base="$NEW_CROSS_DIR/obj/gcc/cc1plus"
trace="$NEW_CROSS_DIR/trace/cc1plus"
python3 -B "$b/live.py" "$base" "$trace" "$QMLCOMM" "$NEW" \
  --sysroot "$SYSROOT" --frozen --pairs 2 &&
python3 -B "$b/verify_live.py" "$NEW/report.json" --control "$base" \
  --traced "$trace" --source "$QMLCOMM" --sysroot "$SYSROOT"
~~~

### Debian 13 amd64 objects / Объектные файлы

Use the driver from [regions/build](../build) in `TRACE`. If the Qt 6.8.2
private headers are unpacked separately, pass `--private "$PRIVATE"` to both
scripts.

Для `TRACE` нужен каталог с драйвером от [regions/build](../build).
Если приватные заголовки Qt 6.8.2 распакованы отдельно, добавь
`--private "$PRIVATE"` к обеим командам Python.

~~~sh
b=next/experiments/regions/batch
base=/usr/lib/igcc/toolchains/16/bin/g++
trace="$TRACE/cxx"
python3 -B "$b/live.py" "$base" "$trace" "$QMLCOMM" "$NEW" --frozen --pairs 2 &&
python3 -B "$b/verify_live.py" "$NEW/report.json" --control "$base" \
  --traced "$trace" --source "$QMLCOMM" \
  --control-cc1plus "$("$base" -print-prog-name=cc1plus)" \
  --traced-cc1plus "$TRACE/cc1plus"
~~~
