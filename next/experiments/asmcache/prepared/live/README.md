# Reuse the parser and the backend in one compiler session

This experiment runs Qt Creator 16.0.1 Lua `settings.cpp` through an isolated
GCC 16.2 x86-64 compiler at -O0. There is no PCH. It measures the time to
produce one object file for each revision. [По-русски](#по-русски)

The later [post-IPA checkpoint](one/late/) with a second parser, overlapping
checks, streamed assembly and exception tracking cut the same two edits to
**6.920 s against 42.301 s**. Including setup that run took 32.531 s against 63.454 s.
Repeating B and C twice each in [both orders](results/eh-repeat-amd64.json)
took 13.789 s against 84.658 s for four warm builds on the same host.
It kept a much larger compiler process alive and accepted
only five candidate sites in the original source. The separate
[equality experiment](one/late/#extending-the-catalog-to-58-sites)
found 53 more sites. A [batch trial](one/late/#eight-and-nine-changed-lines)
checked two revisions with eight and nine changed lines. Together they
took 6.711 s against 42.328 s. The earlier results below use a saved
parser and rerun interprocedural analysis.

The [separate GNU assembler trial](one/QT_SECTIONS.md) measures reuse
after GCC has emitted its listing. The assembler already overlaps other
work in the late experiment, so the two gains cannot be multiplied.

**31.835 s for the two edits, 42.254 s for ordinary GCC.** In the second
run below, overlapping the assembler, searching for literal prefixes and
keeping A in memory cut elapsed time by 24.7% (1.33×). Including the first
build and plugin, the full sequence took 57.265 s against 63.330 s, a
9.6% reduction. These are observations on one file with independent edits
from A. They do not estimate whole-project or clean-build speedups.

### Two audited runs

| Seconds | Overlap only | Direct control | Overlap, fast scan and resident A | Direct control |
|---|---:|---:|---:|---:|
| Plugin and engine check | 0.793 | — | 0.792 | — |
| A, initial compilation | 24.481 | 21.067 | 24.638 | 21.076 |
| B, loop condition | 16.174 | 21.081 | 15.920 | 21.128 |
| C, loop and return value | 16.176 | 21.082 | 15.915 | 21.126 |
| B + C | **32.350** | **42.163** | **31.835** | **42.254** |
| A + B + C + setup | **57.624** | **63.230** | **57.265** | **63.330** |
| All work including validation | 183.699 | — | 183.423 | — |

Totals use unrounded nanoseconds. In both runs B came before its direct
control, C after its direct control. A full initial build cost more. The
two edits saved 9.813 s and 10.419 s respectively across the two runs.
The same 901 functions ran first, followed by 3,548 regenerated functions
and 26,257 skips. All 29,805 intervals and all regenerated bodies in the
suffix passed the byte checks. The memory copy held 135,217,877 bytes of
payload. The copy took 0.170 s to prepare. Preflight and post-checks for
the two edits together fell from 2.159 s to 1.623 s.

Selecting functions took 1.651 s and 0.475 s. Both intervals were entirely
inside assembly of A. The difference between those timings cannot be
subtracted from the elapsed time again. Fast scanning and memory retention
changed together, so this pair cannot separate their effects.

### Check the evidence

Run `python3 -B next/experiments/asmcache/prepared/live/verify_results.py`
from the repository root. It checks the pinned [parser runs](results/combined-amd64.json)
and post-IPA runs with [a fresh parser](results/late-amd64.json)
or [a saved parser](results/prefix-amd64.json),
[the equality comparison](results/bool-amd64.json),
[the streamed build](results/stream-amd64.json) and
[exception tracking](results/eh-amd64.json) including
[both orders](results/eh-repeat-amd64.json) and the
[batch of equality edits](results/batch-amd64.json),
field types, counts, order of controls, overlap arithmetic, setup cost,
totals and break-even estimate. No compiler or source archive is needed.
The public file cannot establish byte equality on its own.

The private runner compared the assembly, object, dependencies, diagnostics
and status against fresh GCC controls before recording any accepted row.
`one/publish.py` checked each retained A and its receipts, rebuilt both
versions of the selector and checked the affected ranges against the
original source and edits. Only a fixed set of numeric fields left the
private machine. The public `rerun` value of 0 means this subsequent audit
did not run the compilers a second time. The original controls are included.

~~~sh
d=next/experiments/asmcache/prepared
python3 -B -Werror "$d/live/one/publish.py" /work/ide.tar.gz /work/parser-trace/cc1plus \
  --run /work/combined "$trusted_sha" --out /work/new-numbers.json
~~~

Supply the SHA-256 of the private combined.json recorded at measurement
time. Add another `--run` for each additional recording with the same
compiler. With `--repeat` the audit also runs the entire experiment and
its independent controls again. It uses the original temporary path so
the dependency file has the same spelling and requires that path to be
absent before it starts. It rejects changed receipts.

### First combined run

| Action | Ordinary GCC 16.2, s | One parser, s |
|---|---:|---:|
| Plugin build and engine check | — | 0.792 |
| A, including parser setup | 21.049 | 26.090 |
| B, one edit | 21.105 | 18.102 |
| C, two edits | 21.073 | 18.113 |
| B and C | **42.177** | **36.216** |
| Full sequence | **63.227** | **63.098** |

One serial run, with totals rounded from nanoseconds. The 1.380 s parser
startup is already included in A. Warm edits used 14.1% less time. The
129 ms difference over the full sequence is too small to draw a conclusion
from a single run. Fresh controls were run for each input.

### Stages and refusal rules

1. Start a lab6 parser after the first common include. Record the token count,
   memory and include search history. A new child handles each revision.
   The parent retains its own open assembly file and the parsed prefix.
2. Open the plugin input, events and position files **in the child**. A file
   descriptor opened before fork would share its file offset with every
   following child. Each output requires exclusive creation.
3. Run A once in record mode, with the assembly event buffer inherited from
   the parser. Only the worker carrying the explicit A token writes a trace.
   Expand order and assembly order must match. Build the table before editing.
4. For B, change the loop comparison. For C, change both the loop and the
   returned enum. Each request still starts from A. Read the prefix limit
   and retention table in the worker. Verify every function number, changed
   frame, retained function and intervening byte range.
5. Require matching object, assembly, dependency output, clean diagnostics
   and exit status. Treat mismatches or a fallback to full compilation as
   a failed experiment. Do not use this plugin for real build products.

### Fresh measurement

Use the same private build environment as the [recording experiment](../).
The lab6 object folder must contain libcpp.a, parser.o, cp-gimplify.o and
incpath.o from one build. The recipe copies the backend archive, relinks
a separate cc1plus and leaves the input compiler trees in place. Choose
new directories. Run one benchmark at a time.

To create those objects from a checkout on Debian 13 amd64, first follow
the [native compiler instructions](../../../../../compiler/README.md#compile-the-checked-in-c-directly).
Use the extracted lab6 source bundle and the matching installed exp2 compiler.
Replace `/work` throughout with a new directory under your own account.
The example uses it for the output of `compiler/prepare`.
Skip that first command when using an existing prepared base.
Place [the pinned Qt Creator archive](../../README.md#files) at
`/work/ide.tar.gz`. The four lab6 objects are used before BOLT.

~~~sh
JOBS=2 bash compiler/prepare ../igcc-lab_0.5.1.lab6_amd64_source /work
python3 -B -Werror compiler/lab6/source.py
python3 -B -Werror compiler/lab6/source.py --stage /work/angle-src
JOBS=2 bash /work/angle-src/compiler/compile /work /work/angle-next
~~~

~~~
d=next/experiments/asmcache/prepared
python3 -B -Werror -m unittest discover -s "$d/live"
python3 -B -Werror -m unittest discover -s "$d/live/one"
JOBS=2 bash "$d/live/one/build" /work /work/angle-next /work/parser-trace
python3 -B -Werror "$d/live/one/combined.py" /work/ide.tar.gz \
  /work/parser-trace/cc1plus /work/combined --rounds 1
python3 -B -Werror "$d/report.py" /work/combined/combined.json
~~~

The first recording includes parser startup. The plugin build is charged
once on top. Fresh independent compiler controls are outside candidate
timings. With two rounds, the edits run in the order B, C, C, B. Both
edits then have a control-first and a candidate-first measurement.

### Optional overlap

Append `--overlap` to the combined command and choose a fresh directory.
For A, the assembler and the Python selector run concurrently. For each
edit, the plugin flushes the checkpoint event after flushing the prefix.
One private assembler may then work on the checked prefix and old suffix
while the compiler finishes. This output is provisional. The final join
must match its input byte for byte. The ordinary checks of the complete
event stream, retained functions, gaps and GCC outputs still apply.
The temporary object is discarded on failure.

Per-stage times can overlap. Compare total_ns for wall time. The report
also gives checkpoint_ns, launch_ns, after_checkpoint_ns and overlap_ns.
The last value counts only assembler time coinciding with the compiler
and final join. It is not a speedup measurement by itself.

One run with `--overlap` took 16.174 s for B and 16.176 s for C, including
preflight and validation. Together they took **32.350 s against 42.163 s**
for fresh direct controls, a 23.3% reduction. On B the compiler reached
the checkpoint after 10.922 s and continued for 4.008 s. All 1.979 s
of assembly overlapped other work. Recording A took 24.481 s against
21.067 s, before the separate plugin build. Each observation comes from
one file on one machine. This run used the original selector.

The optional `--resident` in the combined runner and cost.py retains one
verified immutable copy of A. Every persisted byte and both manifest files
are still checked before and after each request. This avoids rebuilding
the frame and source indexes. The initial cost includes creating this copy.
The payload byte count excludes Python objects and the compiler's own memory.

### One immutable GIMPLE recording on Linux

The combined runner's optional `--sealed` implies `--resident`. The driver
passes a single anonymous file descriptor to the parser. The A worker
writes to it. After that worker exits, the driver requires all four Linux
seals to prevent writes, growth, truncation and further seal changes.
Each later worker uses its own read-only mapping and a bounded cursor with
an exact end check. No replay depends on the file offset left by a sibling.

The on-disk state must match the sealed bytes at startup and at the end.
Each intermediate request checks the seals and both file identities and
timestamps. Other saved files are still compared byte for byte. The report
adds `seal_final_ns` to the one-time cost. This option removes redundant
copies. It still regenerates and compares every GIMPLE dump. A change to
one branch in this fixture affected 16,176 dumps, and another 1,517
functions changed assembly without any change to their dumps. A line
range alone is insufficient to decide which functions are safe to reuse.

### Compatibility check against a previous recording

The earlier prototype can also try a parser on an existing snapshot.
Use a trusted SHA-256 of the original private prepared.json. No other
process may use this working directory during the trial.

~~~
python3 -B -Werror "$d/live/live.py" /work/ide.tar.gz /work/prepared \
  /work/angle/next/cc1plus /work/check --report-sha256 "$trusted_sha"
python3 -B -Werror "$d/report.py" /work/check/live.json \
  --recording /work/prepared/prepared.json
~~~

This quick check compares the results with previously verified receipts.
It makes no new comparative timing claim. Add --verify to run fresh controls.
With --recapture, the first child makes its own temporary GIMPLE state. It
must reproduce the original assembly, object, dependency list, events,
function order and ranges. The diagnostic counts differing state fields,
including declaration identifiers. It never adjusts those numbers.
This mode incurs an extra full A and reports that cost separately.
The original snapshot stays in place. Raw reports and traces remain private.

### What the compatibility check found

On the first trial, the parser declined to reuse the original recording.
Recapturing A inside lab6 produced exactly the same assembly, object,
dependencies, spans and assembly ranges. Both declaration UID counters
were lower by four in all 30,706 frames. GIMPLE text differed in 27,983
frames, including 27,429 bodies. Reusing that earlier state would have
been wrong even with the same object bytes.

The check using the new state took 17.934 s for B and 17.936 s for C,
matching the original control receipts. Setup cost 26.513 s including
22.313 s for the diagnostic recapture. These are single observations
against stored receipts. The combined experiment therefore captures A
in the same parser that will serve subsequent edits.

### Separate fresh-process profile

The following command uses the original recording with the ordinary
driver. It keeps the same validation gates and reports only numbers.

~~~
python3 -B -Werror "$d/live/cost.py" /work/ide.tar.gz /work/prepared \
  /work/cost --report-sha256 "$trusted_sha"
~~~

Use `--serial` to disable tentative assembly or `--no-fork` to discard the
whole worker on a late mismatch instead of keeping a rollback process.
In both modes a refusal invalidates the experiment. `--verify` adds fresh
controls. The GIMPLE text dump is a research aid and cannot establish
semantic identity. See the [earlier counterexamples](../../../functions/).

With `--resident --fast-scan`, four replays reached the first `expand`
gate in 11.307 to 11.354 s. The first spent 0.551 s generating GIMPLE
text and 0.022 s reading the previous dump. A separate `--stages` run
on B reached that gate in 11.378 s. It reached interprocedural analysis
at 9.509 s, then spent 1.830 s there. Three garbage collections took
1.988 s within the earlier phase. These callbacks observe when the compiler
crosses each point. They cannot isolate the cost of individual templates.

In another exploratory run `--drop-reads` removed 846 entries from the
retention plan, 832 after the cut. The number of regenerated suffix
functions fell to 2,716. The edits took 16.027 s and 16.064 s with the
profiling code enabled. This option affects backend work. The much larger
time before the first function motivated the [later checkpoint](one/late/).

## По-русски

В одном процессе lab6 разбираем первый общий заголовок и его зависимости.
Для каждой версии файла создаётся свой дочерний процесс. Опыт рассчитан
на один settings.cpp из Qt Creator 16.0.1, GCC 16.2 x86-64, -O0, без PCH.

В [опыте после межпроцедурного анализа](one/late/#по-русски) с отдельным
парсером, параллельными проверками, передачей данных ассемблеру по мере
готовности и учётом исключений те же правки заняли **6,920 с вместо
42,301 с**. С учётом подготовки получили 32,531 с вместо 63,454 с.
Повторили B и C по два раза [в разном порядке](results/eh-repeat-amd64.json)
на том же стенде. Четыре тёплые сборки заняли 13,789 с вместо 84,658 с.
Понадобилось больше памяти для живого процесса GCC.
В исходном файле отбор прошли всего пять позиций. В [отдельном опыте со
сравнением строк](one/late/#расширение-таблицы-до-58-позиций) нашли ещё
53 позиции. В [следующем опыте](one/late/#изменения-в-восьми-и-девяти-строках)
проверили две редакции с изменениями в восьми и девяти строках. Вместе
они заняли 6,711 с вместо 42,328 с. Ниже описана ранняя версия, в которой
межпроцедурный анализ выполняется заново.

В [отдельном опыте с GNU as](one/QT_SECTIONS.md#по-русски) проверили,
сколько работы можно сохранить после генерации листинга. В позднем
опыте ассемблер уже работает параллельно с компилятором, поэтому
перемножать эти ускорения нельзя.

Первый последовательный опыт включал свежие контрольные сборки каждого
варианта. Парсер запустился за 1,380 с. Это время уже входит в A.
На B и C ушло вместе 36,216 с против 42,177 с у обычного компилятора,
на 14,1% меньше. Весь цикл вместе со сборкой плагина занял 63,098 с
против 63,227 с. Разница в 129 мс по одному опыту слишком мала для вывода
об ускорении всего цикла. Точные этапы приведены в таблице выше.

### Два проверенных запуска

**31,835 с на две правки вместо 42,254 с** у обычного GCC. Во втором опыте
ниже это на 24,7% меньше времени, или 1,33×. Если прибавить первую сборку
и плагин, весь цикл занял 57,265 с вместо 63,330 с. Выигрыш составил 9,6%.
Обе правки применяли к A независимо. Для каждого варианта есть один замер
на одном файле. Время чистой сборки проекта по этим числам предсказать нельзя.

| Секунды | Параллельный ассемблер | Контроль | Плюс быстрый поиск и копия A в памяти | Контроль |
|---|---:|---:|---:|---:|
| Плагин и проверка компилятора | 0,793 | — | 0,792 | — |
| A, исходная сборка | 24,481 | 21,067 | 24,638 | 21,076 |
| B, условие цикла | 16,174 | 21,081 | 15,920 | 21,128 |
| C, цикл и возвращаемое значение | 16,176 | 21,082 | 15,915 | 21,126 |
| B + C | **32,350** | **42,163** | **31,835** | **42,254** |
| A + B + C и подготовка | **57,624** | **63,230** | **57,265** | **63,330** |
| Весь опыт с проверками | 183,699 | — | 183,423 | — |

Итоги рассчитаны до округления. Для B контрольная сборка шла второй, для C
первой. Первая сборка A дороже обычной. На обеих правках первый опыт сэкономил
9,813 с, второй 10,419 с. В обоих запусках компилятор прошёл первые 901 функцию,
заново сгенерировал 3 548 тел в оставшейся части и пропустил ещё 26 257.
Сверили все 29 805 промежутков и каждое заново сгенерированное тело в хвосте.
В памяти сохранили 135 217 877 байт полезных данных за 0,170 с. Проверки
до и после обеих правок вместе сократились с 2,159 до 1,623 с.

Выбор функций занял 1,651 и 0,475 с. Оба раза он целиком уместился во время
работы ассемблера при сборке A. Повторно вычесть разницу из общего времени
нельзя. Быстрый поиск и хранение снимка в памяти включили одновременно,
поэтому разделить их вклад по этим двум запускам нельзя.

### Как проверить

Из корня репозитория выполни
`python3 -B next/experiments/asmcache/prepared/live/verify_results.py`.
Скрипт проверяет хеши [ранних замеров](results/combined-amd64.json),
[опыта с передачей данных ассемблеру](results/stream-amd64.json),
[опыта с учётом исключений](results/eh-amd64.json),
[его повтора в обоих порядках](results/eh-repeat-amd64.json)
и [опыта с несколькими сравнениями](results/batch-amd64.json),
формат полей, количество функций, порядок контрольных сборок, учёт
параллельной работы, суммы и оценку окупаемости. Исходный проект и компилятор
для этого не нужны. По одним числам подтвердить совпадение байтов нельзя.

Во время опыта стенд сравнивал ассемблер, объект, зависимости, диагностику
и код возврата со свежими вызовами GCC. Затем `one/publish.py` повторно
проверил снимок A и записи о результатах, восстановил таблицу функций
двумя способами и сверил границы правок по исходнику. Со стенда ушли только
числа. Значение `rerun` равное 0 означает, что при экспорте не запускали
второй полный цикл. Контрольные компиляции исходного опыта выполнены.

Команда из раздела **Check the evidence** принимает SHA-256 закрытого
combined.json, записанный сразу после замера. Для нескольких опытов с одним
компилятором повторяй `--run`. Ключ `--repeat` повторяет весь опыт вместе
с независимыми компиляциями и дополнительно сравнивает результаты между
запусками. Чтобы пути в файле зависимостей совпали, скрипт заново создаёт
исходный временный каталог. Если этот каталог уже существует, скрипт остановится.

Первый ребёнок пишет снимок A и события вывода ассемблера. До первой
правки проверяем, что порядок функций при входе в expand совпал с порядком
вывода. Потом для каждой правки заново открываем данные снимка и таблицу
функций. Если открыть файлы у родителя до fork, следующие процессы
унаследуют позицию чтения предыдущего. У родителя остаётся свой поток .s,
поэтому проверка и склейка выполняются на копии.

Для нового замера используй команды из раздела **Fresh measurement**.
На Debian 13 amd64 сначала подготовь [базовый компилятор и исходники
lab6](../../../../../compiler/README.md#по-русски). Во всех командах
замени `/work` на новый каталог внутри своей рабочей папки. В примере
`compiler/prepare` создаёт новый каталог `/work`. Если база уже готова,
пропусти эту команду. Помести [архив Qt Creator](../../README.md#files)
в `/work/ide.tar.gz`. Скрипт сборки берёт четыре файла
`libcpp.a`, `parser.o`, `cp-gimplify.o` и `incpath.o` из одного каталога
`/work/angle-next` и собирает отдельный `cc1plus`. BOLT для этого не нужен.

Время запуска парсера входит в A, сборка плагина учитывается один раз.
Проверяем все промежутки между функциями и заново сгенерированные тела.
Отдельно запускаем контрольные -c и -S, требуем совпадения .o, .s и .d,
чистой диагностики и успешного кода выхода. Переход на полную компиляцию
после отказа плагина считается неудачей опыта. Во втором круге меняется
порядок контрольного и опытного запуска для каждой правки.

Раздел **Compatibility check** показывает отдельную проверку на старой A.
По умолчанию сверяемся с контрольными суммами прошлых сборок. Для новых
контролей есть --verify. С ключом --recapture первый ребёнок заново
записывает локальное состояние GIMPLE и показывает различия счётчиков
и рамок, сохраняя старую A. Этот дополнительный прогон оплачивается
полностью. При несовпадении вывода опыт прерывается. Обычной установке
igcc эти инструменты не нужны.


### Что показала проверка совместимости

Первый запуск lab6 отказался использовать старую запись. Новый снимок A
внутри живого парсера дал те же .s, .o, .d и границы функций. При этом
начальные и конечные номера объявлений оказались на четыре меньше во всех
30 706 рамках. Текст GIMPLE отличался в 27 983 случаях, включая 27 429 тел.
Совпадения объекта недостаточно, чтобы безопасно переносить внутреннее
состояние между этими компиляторами.

Новый снимок позволил получить B за 17,934 с и C за 17,936 с. Результаты
сверили с сохранёнными контрольными суммами. На подготовку ушло 26,513 с,
из них 22,313 с стоила повторная запись A. Поэтому в объединённом опыте
сразу записываем A в том же парсере, который затем обрабатывает правки.

### Параллельная работа

С ключом `--overlap` при записи A ассемблер работает параллельно с выбором
функций. При правках он получает проверенное начало нового файла и старый
хвост, пока компилятор заканчивает проходы. Объект остаётся временным.
Сравниваем вход ассемблера с окончательной склейкой байт в байт, затем
проверяем сохранённые тела, промежутки и независимые результаты GCC.
Для сравнения времени используй total_ns. Складывать длительности
одновременных этапов нельзя.

С `--overlap` для B получили 16,174 с и для C 16,176 с, включая проверки.
Вместе это **32,350 с против 42,163 с** у обычного GCC, на 23,3% меньше.
В случае B компилятор дошёл до точки сохранения за 10,922 с, а оставшаяся
работа заняла 4,008 с. Все 1,979 с ассемблера прошли параллельно.
На запись A ушло 24,481 с против 21,067 с без учёта разовой сборки
плагина. Это по одному замеру на одном файле, со старым алгоритмом поиска.

В режиме `cost.py` видно время до первой функции, записи GIMPLE, чтения
старого состояния, создания процесса для отката и ассемблера. Аргумент
`--serial` отключает параллельную сборку. С ключом `--no-fork` поздняя
ошибка завершает весь процесс. Любой отказ отменяет опыт. Совпадение
текста GIMPLE само по себе [не доказывает корректность](../../../functions/).

Ключ `--resident` в combined.py и cost.py хранит в памяти одну проверенную
копию A. Каждый байт снимка и оба файла описания сверяются до и после
каждого запроса. Индексы функций и строк можно использовать повторно.
Первоначальная стоимость включает подготовку копии, а размер полезных
данных не учитывает объекты Python и память самого компилятора.

На Linux `--sealed` в combined.py включает `--resident` и передаёт парсеру
один дескриптор анонимного файла. Первая компиляция записывает в него A.
После её завершения ядро запрещает запись, рост, усечение и изменение
набора запретов. Следующие процессы читают отображение файла с отдельной
позицией для каждого процесса. Проверки границ охватывают каждый кадр
и точный конец файла.

Дисковая копия состояния сверяется целиком в начале и в конце. Между
правками проверяются идентификаторы и метаданные обоих файлов и запреты
ядра. Остальные данные снимка всё так же сверяются побайтово. Время
заключительной проверки `seal_final_ns` входит в разовую стоимость.
Убираем лишнее копирование. Для каждой функции по-прежнему печатаем
и сравниваем GIMPLE. В этом примере правка одного ветвления изменила
16 176 распечаток. Ещё у 1 517 функций распечатки совпали, а ассемблер
изменился. Границ правки в исходнике для безопасного пропуска недостаточно.

С `--resident --fast-scan` в четырёх запусках до первой функции проходило
от 11,307 до 11,354 с. В первом из них на печать GIMPLE ушло 0,551 с,
на чтение старых данных — 0,022 с. В отдельном опыте с `--stages`
версия B дошла до первого `expand` за 11,378 с. До межпроцедурного
анализа прошло 9,509 с, включая 1,988 с на три сборки мусора. Сам анализ
занял 1,830 с. По этим отметкам нельзя выделить время одного шаблона.

Отдельный запуск `--drop-reads` снял с повторной генерации 846 позиций
плана, из них 832 после границы. В этой части осталось 2 716 функций.
С профилированием правки заняли 16,027 и 16,064 с. Это экономит время
генерации кода. Большие расходы до первой функции подтолкнули нас к
[более поздней точке сохранения](one/late/#по-русски).
