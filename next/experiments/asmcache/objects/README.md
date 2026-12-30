# Reusing a C++ object across two edits

Can the second edit in the [three-generation experiment](../) be represented
by a change to one reference in the existing B object? [По-русски](#по-русски)

`Utils::TriState::Default` and `Utils::TriState::Enabled` are static objects
in Qt Creator 16.0.1, `src/libs/utils/aspects.h`. The lambda in
`src/plugins/lua/bindings/settings.cpp` already uses both of them. B has
the loop change on line 403. C keeps that change and returns `Enabled` in
place of `Default` on line 512.

### A verified change in one ELF field

The [recorded probe](results/probe.json) reproduced all three ordinary
[GCC object digests](../results/chain.json). In B → C the fourth of four
loads in function 776 changed its reference, 276 bytes into the function.
The assembler produced the same instruction bytes, relocation type 42
(`R_X86_64_REX_GOTPCRELX`) and addend −4. Replacing the 32-bit symbol
index at file offset 15,020,972 from 46,817 to 46,814 reproduced **all
28,144,224 bytes** of C.o. No symbol, code or unwind data had to be added.

| Observed ELF changes | A → B | B → C | A → C |
| --- | ---: | ---: | ---: |
| File size difference in bytes | −8 | 0 | −8 |
| Sections at a different file offset | 52,589 | 0 | 52,589 |
| Resized sections | 1 | 0 | 1 |
| Changed code / exception / symbol sections | 1 / 2 / 1 | 0 / 0 / 0 | 1 / 2 / 1 |
| Changed RELA sections | 123 | 1 | 123 |
| Changed relocation entries | 16,185 | 1 | 16,185 |
| Different offset / addend / symbol fields | 10,437 / 5,748 / 0 | 0 / 0 / 1 | 10,437 / 5,748 / 1 |

Each file had 79,892 section headers including section zero, 27,301 groups,
78,053 symbols and 125,303 relocations. All section indices paired. The
loop edit A → B changed 127 section payloads. Moving later sections affects
their file offsets even when the payloads are identical. The symbol change
in A → C affected an entry already counted for the loop change. Only B → C
was reconstructed by this probe.

Indexing B took 419 ms and building the candidate took 315 ms, including
6 ms for assembling a 627-byte fragment. Assembling the full C input took
4.408 s. The [paired experiment](time_objects.py) also charges for reading
and checking B.o on each repetition. The snapshot format itself does not
yet store this extra 28,144,224-byte object.

[probe.py](probe.py) first verifies the private snapshots against the
independent compiler controls. It feeds the saved assembly to the same
driver and requires each recreated object to match `control.obj` in the
original report. The order is A, B, a small assembly fragment, then C.
The candidate is frozen before C is assembled. The input checks already
know the complete C assembly and the expected digest. The constructor
itself takes only B.o, the two recorded assembly intervals, their identities
and the fragment assembler.

* The two intervals must differ at exactly one checked reference. The old
  function must already load the desired target. The trial assembles the
  original TriState loads and the one replacement in a single small file.
* [elf.py](elf.py) reads ELF64 little-endian x86-64 relocatable objects,
  including extended section counts and symbol section indices. Every
  sampled instruction must match the corresponding B.o bytes, reference
  order, relocation kind, offset and addend. The new load must preserve
  the same instruction bytes and relocation form.
* The candidate changes the symbol index of that single existing ELF64
  RELA record to the unique existing target index **in B.o**. The comparison
  covers every byte of C.o. A mismatch or unsupported case returns status
  2. The report distinguishes a refusal from a candidate mismatch. The
  section comparison counts raw changes at matching section indices. It
  reports unpaired sections separately.
* The A → B loop edit is inspected only. Handling such an edit would
  require checking address changes throughout the affected sections.

### Comparing the final assembler stage

The [timer](time_objects.py) stages an independently checked B.o, both
intervals and the entire C assembly on disk. Four pairs alternate which
method runs first. Each full invocation starts with the complete C assembly
already written. Each replacement rereads and checks the B object and both
intervals, rebuilds the ELF index, assembles the fragment and writes a
new object. `produce_ns` ends at output production. `ns` also includes
rereading and hashing the output for both methods. Each pair must have the
ordinary C digest and two byte-identical results. Initial staging, preparing
B.o, checking the snapshots and generating either version of the source
assembly fall outside these times. The filesystem cache can be warm.

The single [probe](probe.py) records its narrower timing separately.
`trial.ns` includes fragment preparation, assembly, candidate creation,
hashing, writing and rereading. The B index is timed separately in
`indexed_ns`. These experiments measure one stage of one supported edit.

### Loop edit and metadata

The [isolation check](isolate.py) compares the complete object pair first.
It assembles both versions of the entire changed interval including CFI
directives and the language-specific exception table. It reports code,
symbol, relocation, frame and exception data that a size change alone
cannot explain. This is a diagnostic using both complete controls.

The [independent attempt](relayout.py) takes A.o, the old assembly
and the two recorded intervals. It can recover a limited set of string
definitions and an explicit alignment from the old assembly. It assembles
both intervals, checks the old instructions and references and replaces the
code, the unwind record (FDE) and the language-specific data area (LSDA).
It requires stable metadata widths, updates affected symbols and RELA fields
and recalculates the physical offsets of later sections with their original
alignment. It freezes the object before assembling B.o. Unsupported inputs
and any mismatch with the complete B.o prevent acceptance.

The [small relocation tests](test_relayout.py) cover forward, reverse and
identity changes. A direct call back across the cut can be resolved in the
original section without a relocation. In this case full comparison catches
stale instructions. An optional `--local-refs` mode checks disassembly of
A with `/usr/bin/objdump`. It handles a limited set of direct calls, jumps
and RIP-relative LEA instructions pointing to function entries. The full
comparison is still required.

### Run

The local tests need Python 3.11+ and Clang targeting Linux x86-64 or
native Linux x86-64 G++. They include C++ code and an ELF with more than
65,280 sections. No generated object is executed. From the repository root
use the following commands. The first audit checks the saved report and
the [original chain](../results/chain.json) without any large files.

```bash
e=next/experiments/asmcache/objects
python3 -B -Werror -m unittest discover -s "$e"
python3 -B "$e/audit_objects.py"
```

For the live measurements use Bash on the GCC 16.2 Linux x86-64 machine
that saved the three snapshots. Keep [the original harness](../) and the
[five measurement files](tools.sha256) together. The code uses private
temporary directories. Choose a fresh output directory and preserve each
JSON, including diagnostic reports from a refusal. Run the five commands
independently. An exit status of 2 signals a refusal or a mismatch.

```bash
(cd "$e" && sha256sum -c tools.sha256)
IGCC_ELF_TEST_GNU=1 python3 -B -Werror -m unittest discover -s "$e"
inputs=(/work/ide.tar.gz /work/asmcache1 log/asmcache1-{A,B,C}.json)
out=$(mktemp -d)
python3 -B "$e/probe.py" "${inputs[@]}" > "$out/probe.json"
python3 -B "$e/time_objects.py" "${inputs[@]}" > "$out/pairs.json"
python3 -B "$e/isolate.py" "${inputs[@]}" > "$out/isolate.json"
python3 -B "$e/relayout.py" "${inputs[@]}" > "$out/relayout.json"
python3 -B "$e/relayout.py" "${inputs[@]}" --local-refs > "$out/relayout-local.json"
```

[The object audit](audit_objects.py) checks report identities, ELF counts,
all three ordinary control digests and the consistency of the comparisons.
[The paired audit](audit_pairs.py) requires both the probe and a paired
report. Each default JSON input requires a sibling `.sha256` containing
the lowercase digest alone. For a second AMD run, `--amd` selects
`amd/results/` under this directory and `../amd/results/chain.json`.
Keep each set with its own chain. Use the following after saving both
reports and digests for that machine.

```bash
python3 -B "$e/audit_objects.py" --amd
python3 -B "$e/audit_pairs.py" --amd
```

## По-русски

Проверяем одну замену в объектном файле. В B уже изменено условие цикла
на строке 403. В C дополнительно меняется возвращаемый объект на строке
512. Оба статических объекта `Utils::TriState` уже используются в одной
функции.

### Проверенная замена одного поля ELF

В [запуске на GCC 16.2](results/probe.json) хеши всех трёх объектов совпали
с [независимыми сборками](../results/chain.json). При переходе B → C
изменилась четвёртая из четырёх ссылок в функции 776. Поле перемещения
находилось в 276 байтах от начала функции. Ассемблер дал прежние байты
инструкции, тип 42 (`R_X86_64_REX_GOTPCRELX`) и добавку −4. Замена 32-битного
индекса символа с 46 817 на 46 814 по смещению 15 020 972 в файле
воспроизвела **все 28 144 224 байта** C.o.

В [таблице изменений](#a-verified-change-in-one-elf-field) видно, почему
правка цикла требует другого подхода. A → B уменьшила файл на восемь байтов,
сместила 52 589 секций и изменила содержимое 127 из них. В 123 секциях
RELA поменялось 16 185 записей, в том числе 10 437 смещений и 5 748 добавок.
Изменились также секция кода, две секции с данными исключений или раскрутки
и одна секция таблиц символов. В A → C смена символа попала в одну из уже
изменённых записей. В этом опыте воспроизведён только переход B → C.

В каждом файле 79 892 заголовка секций, включая нулевой, 27 301 группа,
78 053 символа и 125 303 перемещения. Все секции удалось попарно сопоставить.
Разбор B занял 419 мс, создание кандидата ещё 315 мс, из которых 6 мс ушли
на сборку фрагмента в 627 байт. Полная сборка ассемблера C заняла 4,408 с.
[Парный тест](time_objects.py) дополнительно учитывает чтение и проверку
B.o в каждом повторе. Для такого способа нужно хранить ещё 28 144 224 байта
самого B.o сверх текущего снимка.

[Запуск](probe.py) проверяет исходные снимки и заново собирает объекты из
сохранённого ассемблера тем же драйвером. Хеш каждого должен совпасть с
`control.obj` в исходном отчёте. Сначала собираются A и B, затем короткий
фрагмент и кандидат. Только потом собирается контрольная C.

В небольшом фрагменте ассемблер проверяет исходные инструкции чтения
TriState и одну новую инструкцию. Сверяются байты, порядок ссылок, вид,
смещение и добавка релокации. [Разбор ELF](elf.py) учитывает расширенную
нумерацию секций. При полном совпадении условий разрешена замена только
индекса символа в одной записи RELA на уже существующий индекс из B.o.
С полученным объектом сравниваются все байты C.o. При отказе или расхождении
код выхода равен 2. В отчёте отдельно перечислены изменения секций с
совпадающими индексами и число секций без однозначного сопоставления.

### Как устроен замер

[Парное сравнение](time_objects.py) четыре раза чередует порядок двух
способов. Для обычной сборки на диске уже есть полный ассемблер C.
Для замены заново читаются и проверяются B.o и оба интервала, строится
индекс, собирается короткий фрагмент и записывается результат. Время
`produce_ns` заканчивается при получении нового файла. В `ns` дополнительно
входят чтение и хеширование результата для обоих способов. В каждой паре
проверяются все байты и соответствие хешу обычной сборки C. Исходная
подготовка B.o, проверка снимков и получение ассемблера в замер не входят.
Повторные чтения могут использовать файловый кеш ОС.

В первом одиночном опыте отдельно измерены `trial.ns` и `indexed_ns`.
Первая величина включает подготовку фрагмента, его сборку, создание,
хеширование, запись и чтение кандидата. Вторая показывает стоимость
разбора B. По этим данным нельзя оценить ускорение всего проекта.

### Правка цикла и данные исключений

[Диагностика](isolate.py) использует оба полных объекта. Она отдельно
собирает два варианта функции вместе с директивами раскрутки и таблицей
обработчиков. Сверяет машинный код, привязки ссылок и метаданные, проверяет
сдвиг символов и перемещений по всему файлу.

[Независимая попытка](relayout.py) использует A.o, ассемблер A и два
интервала функции. Из старого текста можно взять недостающие определения
простых строк и директиву выравнивания следующей функции. После проверки
старых инструкций и ссылок меняются тело, запись раскрутки FDE и таблица
LSDA. Требуются прежние размеры метаданных. Для символов и перемещений
пересчитываются адреса, для последующих секций учитывается выравнивание.
Полная сборка B.o выполняется только после записи кандидата во временный
каталог. Неподдержанные случаи и расхождения приводят к отказу.

В [локальных тестах](test_relayout.py) проверяются оба направления,
тождественная замена и вызов соседней функции. При обратном вызове через
границу правки ассемблер способен вычислить адрес без записи перемещения.
Полное сравнение обнаруживает устаревшую инструкцию. Режим `--local-refs`
сверяет дизассемблированный A.o с его исходными байтами. Поддержаны
некоторые прямые вызовы, переходы и RIP-относительная загрузка адреса
функции через LEA. Проверка всего результата остаётся обязательной.

### Запуск и автономная проверка

[Все команды собраны выше](#run). Для локальных тестов нужны Python 3.11+
и Clang с целью Linux x86-64 либо родной G++ на Linux x86-64. Машинный
код в тестах не запускается. На стенде с исходными снимками нужны та же
цепочка GCC 16.2, Bash и пять [проверяемых файлов](tools.sha256). Запускай
пять измерений по отдельности и сохраняй JSON, в том числе при коде 2.
Объектные файлы остаются во временном каталоге и удаляются после проверки.

[Автономная проверка](audit_objects.py) сверяет хеши, инструменты,
размеры и согласованность трёх сравнений. [Проверке пар](audit_pairs.py)
дополнительно нужен отчёт замеров. Для каждого сохранённого JSON нужен
соседний файл `.sha256` с одной контрольной суммой в нижнем регистре.
Ключ `--amd` использует отдельные отчёты `amd/results/` и соответствующую
цепочку `../amd/results/chain.json`. Для повторного сравнения всех байтов
понадобятся исходные снимки.
