# GCC 16.2 constant and section events

[Selective replay after two edits](SELECTIVE.md) · [Частичная генерация кода после двух правок](SELECTIVE.md#по-русски)

Observe one ordinary C++ translation unit on x86-64. The probe inserts calls
in a private copy of `gcc/varasm.cc` after checking its full SHA-256 against
`generate.py`. It neither skips passes nor changes the replay plugin.
The Debian build uses an existing native build and [backend.mk](../../backend.mk).
It replaces one member of a copied backend archive and relinks a private
`cc1plus`. No installation. Use an empty output path in a private work area.

## Debian run

From the kit root, as the unprivileged owner of the native build, run

```sh
D=next/experiments/asmcache/varasm
IGCC_VARASM_SOURCE=/work/src-igcc python3 -B -Werror -m unittest discover -s "$D"
"$D/build" /work /work/varasm1
python3 -B "$D/smoke.py" /work/varasm1/cxx
python3 -B "$D/smoke.py" /work/varasm1/cxx --bulk
```

The smoke test compares complete assembly at `-O0` and `-O2` against
`/usr/lib/igcc/toolchains/16/bin/g++`, first with tracing disabled, then
twice with tracing enabled. Both traces must agree. The larger input adds
96 callers and debug info. An optional private control uses
`"$D/build" /work /work/varasm0 base` and `--control /work/varasm0/cxx`.
Generation and unit tests take no network access. Without the source tree
the positive whole-file test is skipped. The settings runner and its tests
also import the existing [asmcache helpers](../README.md#files). If copying
only this directory and the build recipe, select `-p test_varasm.py` for discovery.

## Pinned settings.cpp

**967 labels reserved, 966 emitted.** On Linux x86-64, all three [source versions](../) produced the same sequence of 136,228 numeric events, including 30,706 function starts and ends. All 965 tree constants were emitted. The RTL pool reserved two more numbers. Only one was marked and emitted. Each of the six instrumented compiles matched its own fresh `-S` control, including the depfile and diagnostics. The three assemblies differed from each other as expected.

Counting `.LC` definitions would therefore miss one allocation. This observation motivates a replay test that retains the functions using the RTL pool. It does not establish the cause of any particular [interval mismatch](../sections/) on its own.

With the [asmcache files and compilation plan](../README.md#files) in their
repository locations, run

```sh
python3 -B "$D/run_settings.py" /work/ide.tar.gz /work/varasm1/cxx /work/varasm-settings1
```

The last path must be new. The runner checks the archive, plan, job options
and all three source hashes. For each version the ordinary driver and two
traced invocations must agree on the entire assembly, diagnostics and
dependency file. The two logs must match byte for byte. It checks the header
contents from the dependency list and the order of actual LC definitions.
Here `reserved_total` includes partition and LF numbers. `unused_lc` counts
reserved LC numbers absent from assembly. The fixed `-O0` job rejects aliases.
The output is three private numeric traces and `settings.json`. The report
includes the first differing events for AC, AB and BC. An empty difference
means the event fields agreed, even when the implementation changed.
No plugin, object compilation or project installation is involved.

For two preprocessed inputs in the same controlled environment, use an
absolute, unused trace path per invocation. Preserve the original workload's
flags when testing a real edit. For example, a minimal pair uses

```sh
out=/work/varasm1
IGCC_VARASM_LOG="$out/A.bin" "$out/cxx" -O0 -S A.ii -o "$out/A.s"
IGCC_VARASM_LOG="$out/B.bin" "$out/cxx" -O0 -S B.ii -o "$out/B.s"
python3 -B "$D/check.py" "$out/A.bin" --compare "$out/B.bin"
python3 -B "$D/check.py" "$out/A.bin" --label 0
```

The trace target is opened exclusively with mode 0600. A relative path, a
pre-existing file or an I/O failure causes cc1plus to exit with status 125.
Check compiler success before interpreting results. The reader requires one
complete shared-pool phase. LTO, PCH and multi-input invocations are outside
the experiment. Keep traces separate from any archived snapshots.

## Interpretation

Each record holds six little-endian 32-bit words. The fields are event tag,
`cfun->funcdef_no`, UID of `current_function_decl`, UID of a related declaration,
key and detail. Missing function or declaration fields are all ones.
The reader prints a one-based event position ahead of the decoded fields.
No source text, symbol or section name, pointer, path, or constant value is
recorded. There are at most 262144 events plus two records for the header
and footer, 6291504 bytes total. The reader rejects overflow, interruption,
unknown tags, inconsistent allocation order and checksum errors. The word
checksum detects accidental corruption only.

| Event | Key | Detail |
|---|---|---|
| 1 partition, 2 static space | Reserved number shared by four boundaries, or LF number | 0 |
| 3 tree allocation | LC number | Tree code |
| 4 RTL allocation, 11 RTL hit | LC number | 1 for the shared pool |
| 5–6 assembly start/end, 10 local initialization, 17–18 shared pool start/end | Next unused number | 0 |
| 7 tree request | Defer flag | Already written |
| 8 tree written, 14 deferred use | Tree code or pending count before decrement | 0 |
| 9 direct tree output, 20 block output | Alignment in bits | Section flags |
| 12 RTL label, 13 first mark | LC number | Alignment in bits or 1 |
| 15 alias output, 16 alias selection | LC number | Donor LC number |
| 19 actual switch through switch_to_section | 1 text, 2 readonly, 3 data, 0 other | Flags before SECTION_DECLARED is set |

`--label` joins later tree events by declaration UID and prints at most
16 rows. `--compare` reports the first differing row overall and separately
for allocation, marking, emission and switching. It compares raw UIDs,
which can drift after an edit. A function number or an initialization count
cannot stand in for a plugin frame index. A label can be reserved and never
emitted. Section classes intentionally group distinct named sections.
Neither matching traces nor a checksum establishes assembly equality.
Compare complete outputs independently.

# События констант и секций GCC 16.2

**GCC зарезервировал 967 номеров, а вывел 966 меток.** На Linux x86-64 у [всех трёх версий](../) совпала последовательность из 136 228 числовых событий. В каждой было 30 706 начал и столько же концов функций. Все 965 констант на уровне деревьев попали в ассемблер. На уровне RTL компилятор выделил ещё два номера и использовал только один. Шесть сборок с наблюдением совпали со своими независимыми проверками `-S` по ассемблеру, зависимостям и диагностике. Между версиями сам ассемблер различался.

Если судить по числу определений `.LC`, мы пропустим одно резервирование. Следующий опыт должен проверить, что изменится, если заново компилировать функции, обращающиеся к пулу RTL. Причину конкретных [различий между функциями](../sections/) по одному счётчику установить нельзя.

Опыт отслеживает одну единицу трансляции C++ на x86-64. Генератор сверяет
SHA-256 всего исходного `gcc/varasm.cc` и добавляет вызовы только в отдельную
копию. Команды в разделе Debian выше запускаются из корня комплекта от
обычного пользователя. Нужны этот каталог, [backend.mk](../../backend.mk),
исходники и готовая нативная сборка в `/work`. Файл `build` заменяет один
объект в копии библиотеки и компонует отдельный `cc1plus`. Плагин остаётся
прежним, установки в систему нет.

`smoke.py` сравнивает весь ассемблерный вывод при `-O0` и `-O2` с обычным
компилятором. Для каждого режима проверяются запуск без журнала и два
запуска с ним. Повторные журналы должны совпасть. Ключ `--bulk` добавляет
96 функций и отладочную информацию. В отсутствие исходного дерева тест
генерации на полном оригинале пропускается.

Для опыта с `settings.cpp` перенеси также [обвязку asmcache](../README.md#files)
и закреплённый план компиляции. Команда `run_settings.py` выше создаёт новый
каталог с `A.bin`, `B.bin`, `C.bin` и `settings.json`. На каждую версию приходятся
три запуска `-S`. Обычный компилятор и два запуска с трассировкой должны дать
одинаковый ассемблер, диагностику и файл зависимостей. Журналы сверяются
побайтово. Проверяются хеши заголовков и порядок определений в ассемблере.
В `reserved_total` включены также номера разделов функции и LF. Поле
`unused_lc` учитывает только зарезервированные LC без определения.
В отчёте приведены первые различия для AC, AB и BC. Если различий нет,
совпали наблюдаемые числовые поля. Код функций при этом может меняться.

Для каждого запуска задай новый абсолютный путь в `IGCC_VARASM_LOG`.
Файл создаётся с правами 0600. Относительный или занятый путь и ошибка
записи завершают cc1plus с кодом 125. Сначала проверь успех компиляции.
Читатель требует завершённого этапа общего пула. LTO, PCH и несколько
входных файлов за один вызов здесь не проверяются.

В таблице выше приведены коды событий и два последних поля записи.
Перед ними идут код события, номер функции, UID текущей функции и UID
связанного объявления. Имена, исходный текст, адреса и значения констант
в журнал не попадают. Предел составляет 262144 события и две служебные
записи по 24 байта. Переполнение, обрыв записи, нарушение порядка выдачи
номеров и неверная контрольная сумма приводят к отказу.

`--label` показывает до 16 событий для выбранного номера. Для дерева связь
с последующими событиями устанавливается через UID объявления. `--compare`
находит первое отличие во всём потоке и отдельно при резервировании,
разметке, выводе и переключении секций. После правки сами UID могут
сместиться. Номер функции и счётчик инициализаций не дают индекс функции
в плагине. Зарезервированная метка может не попасть в вывод, а разные
именованные секции могут иметь один класс. Совпадение журналов требует
независимой побайтовой проверки ассемблера.
