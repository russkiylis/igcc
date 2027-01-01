# Assembling two revisions with eight and nine edited lines

**4.15× for four assembler passes on one amd64 host.** The two revisions
were each assembled twice from the same base. Counting the initial
assembly and preparation gives **1.84×** over five passes. The
[complete compiler experiment](late/#eight-and-nine-changed-lines)
already overlaps assembly with other work. Its speedup cannot be
multiplied by these ratios. [По-русски](#по-русски)

| Assembler time, seconds | Full | Reuse |
|---|---:|---:|
| Original A with preparation | 2.0077 | 3.5146 |
| Eight lines, both orders | 4.0084 | 0.9423 |
| Nine lines, both orders | 4.0278 | 0.9943 |
| Four passes on edited listings | **8.0362** | **1.9366** |
| A and all four passes | **10.0440** | **5.4511** |

The [recorded run](../results/qt-many-amd64.json) uses Qt Creator 16.0.1
`src/plugins/lua/bindings/settings.cpp`, GCC 16.2 at `-O0`, GNU as and no
PCH. A is unchanged. One revision inverts eight string comparisons at
lines 101, 103, 105, 107, 109, 114, 120 and 122 in one function. The other
keeps all eight changes and changes `<=` to `<` in a second function on
line 403. GCC emitted one listing per revision. The two repetitions reverse
the order of the full and partial assembly. This covers nine distinct
source lines and two edited listings in a single translation unit.

### Why a faster assembler did not promise a faster rebuild

In [two warm builds](../results/eh-amd64.json), [four repeats](../results/eh-repeat-amd64.json)
and [two multi-line builds](../results/batch-amd64.json), the existing pipeline
already finished assembly **29–92 ms before compilation ended**. These were
eight observations of four revisions. In every row of `reports[0].rows`,
`compile_ns - checkpoint_ns - launch_ns - assemble_ns` was positive.
The [timers](../pipeline.py) share a clock. This calculation excludes the
final join. Shortening assembly alone would save no waiting time on that
schedule, assuming unchanged compiler timing. Building the index would
still cost time on A. An end-to-end test is needed if compilation gets
shorter or several files compete for cores.

### What the index saves

The [single-loop trial](QT_SECTIONS.md) walked all the symbol and relocation
tables for every edit. Here the initial pass records which entries fall
inside either function, between them or after both. Preparing A costs
1.5068 s extra, including 0.1603 s to identify the functions and build
that index. The timer charges preparation once. It uses only A.

On each edit the runner verifies the changed assembly and regenerates the
entire ordinary `.text` section with GNU as. It checks all 11,152 code
relocations against the expected references and validates the two exception
records. It then updates 16,809 relocation fields and adjusts symbol values
and section offsets. The first function grows. When the loop also shrinks,
later entries must account for **both** changes. The resulting objects
have 28,144,256 and 28,144,248 bytes respectively. The two modes cover
different edits, so these results cannot isolate the index's contribution
by comparing them with the single-loop benchmark.

Each reuse time includes the input check, assembly, metadata checks,
reconstruction, writing and reading the temporary object. Every result
must match full assembly. Fresh ordinary `-c` builds of A and both
revisions independently check object bytes, dependencies, exit status
and diagnostics outside the table. The complete experiment took 140.3514 s.
An unknown change or any difference stops the trial. No object is installed.

### Check or repeat

Run the offline checks from the repository root with Python 3.11 or later.
They verify the source and transcript hashes, timing sums and order.
The tests cover the offset calculation for both variants. Repeating the
builds is necessary to establish byte equality independently.

~~~sh
d=next/experiments/asmcache/prepared/live/one
python3 -B -Werror "$d/check_many.py"
python3 -B -Werror "$d/test_qt_many.py"
~~~

For a fresh run use Linux amd64 with the [same environment](QT_SECTIONS.md#verify-or-repeat)
and set `QT_CREATOR_TAR` to the [pinned archive](../../../README.md#files).
The checker accepts five complete JSON lines and writes a new numeric file.

~~~sh
(
  set -eu
  d=next/experiments/asmcache/prepared/live/one
  out=$(mktemp -d)
  python3 -B -Werror "$d/qt_many.py" "$QT_CREATOR_TAR" "$out" --rounds 2 > "$out/run.jsonl"
  python3 -B -Werror "$d/check_many.py" --capture "$out/run.jsonl" --output "$out/numbers.json"
  printf '%s\n' "$out/numbers.json"
)
~~~

## По-русски

**В четырёх проходах ассемблера на одном компьютере amd64 получили ускорение
в 4,15 раза.** Две редакции собирали по два раза из одного исходного
состояния. Если добавить первую сборку и подготовку, за пять проходов
получается **1,84 раза**. В [опыте с полным компилятором](late/#изменения-в-восьми-и-девяти-строках)
ассемблер уже работает параллельно с другими этапами. Перемножать ускорения нельзя.

| Время ассемблера, с | Полный проход | С повторным использованием |
|---|---:|---:|
| Исходная A с подготовкой | 2,0077 | 3,5146 |
| Восемь строк, оба порядка | 4,0084 | 0,9423 |
| Девять строк, оба порядка | 4,0278 | 0,9943 |
| Четыре прохода по изменённым листингам | **8,0362** | **1,9366** |
| A и все четыре прохода | **10,0440** | **5,4511** |

В [этом замере](../results/qt-many-amd64.json) использовали файл
`src/plugins/lua/bindings/settings.cpp` из Qt Creator 16.0.1, GCC 16.2
с `-O0` и GNU as, без PCH. A — исходная версия. В одной редакции поменяли
`==` на `!=` в строках 101, 103, 105, 107, 109, 114, 120 и 122 одной функции.
В другой сохранили все восемь замен и поменяли `<=` на `<` в строке 403
второй функции. Для каждой редакции GCC выдал один листинг. В двух повторах
полный и сокращённый проходы запускали в разном порядке. Всего проверили
девять разных строк и два изменённых листинга одной единицы трансляции.

### Сколько придётся ждать после правки

В [двух тёплых сборках](../results/eh-amd64.json), [четырёх повторах](../results/eh-repeat-amd64.json)
и [двух сборках с несколькими правками](../results/batch-amd64.json) ассемблер
уже заканчивал **за 29–92 мс до конца компиляции**. Это восемь замеров
на четырёх версиях файла. Во всех строках `reports[0].rows` разность
`compile_ns - checkpoint_ns - launch_ns - assemble_ns` положительна.
[Время](../pipeline.py) отсчитывалось от одних часов, этап склейки сюда
не входит. Пока компиляция занимает столько же, ускорение ассемблера
само по себе не сокращает ожидание. А за подготовку индекса на A
придётся заплатить. Когда сократим время компиляции или запустим
несколько файлов одновременно, весь цикл нужно измерить заново.

### Что даёт индекс

В [опыте с одной правкой цикла](QT_SECTIONS.md#по-русски) при каждом
изменении приходилось обходить все таблицы символов и релокаций. Теперь
при подготовке A запоминаем, какие записи относятся к изменяемым функциям,
какие лежат между ними и какие идут после обеих. Подготовка занимает
дополнительно 1,5068 с. Сюда уже входят 0,1603 с на поиск двух функций и
построение индекса. Подготовка оплачивается один раз и использует только A.

После правки проверяем изменённый листинг и целиком заново собираем
основную секцию `.text` через GNU as. Проверяем все 11 152 релокации кода
и данные обработки исключений в обеих функциях. Обновляем 16 809 полей
релокаций, позиции символов и смещения секций. Первая функция растёт.
Если одновременно укорачивается цикл, для поздних записей нужно учесть
**оба изменения**. Получились объекты размером 28 144 256 и 28 144 248 байт.
Замеры с одной и несколькими правками отличаются входными данными. По их
сравнению нельзя выделить вклад одного только индекса.

Время повторного использования включает проверку входа, ассемблирование,
проверку метаданных, восстановление объекта, его запись и чтение. Каждый
результат сверяем с полным проходом ассемблера. Отдельно запускаем обычный
`-c` для A и обеих редакций и сравниваем байты объектов, зависимости,
коды завершения и диагностику. Эти проверки за пределами таблицы.
Весь опыт занял 140,3514 с. Незнакомая правка или расхождение останавливают
опыт. Объекты в проект не попадают.

### Как проверить и повторить

Из корня репозитория запусти проверку с Python 3.11 или новее. Она проверит
хеши скриптов и отчёта, суммы времени и порядок запусков. Тесты сверяют
расчёт смещений для обоих вариантов. Для независимой проверки совпадения
байтов нужно повторить сами сборки.

~~~sh
d=next/experiments/asmcache/prepared/live/one
python3 -B -Werror "$d/check_many.py"
python3 -B -Werror "$d/test_qt_many.py"
~~~

Для нового замера нужна [та же среда Linux amd64](QT_SECTIONS.md#как-проверить-и-повторить).
Укажи в `QT_CREATOR_TAR` путь к [зафиксированному архиву](../../../README.md#files).
Скрипт прочитает пять полных строк JSON и создаст новый файл с числами.

~~~sh
(
  set -eu
  d=next/experiments/asmcache/prepared/live/one
  out=$(mktemp -d)
  python3 -B -Werror "$d/qt_many.py" "$QT_CREATOR_TAR" "$out" --rounds 2 > "$out/run.jsonl"
  python3 -B -Werror "$d/check_many.py" --capture "$out/run.jsonl" --output "$out/numbers.json"
  printf '%s\n' "$out/numbers.json"
)
~~~
