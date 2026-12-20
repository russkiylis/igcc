# GCC research

[По-русски](#исследования-gcc)

The compiler shipped in igcc is built from the Debian GCC source package. The [patches used in a build](../patches/) are separate from the experiments in this directory. An experiment can include a failed idea, a compiler with counters, or a proposed change with incomplete correctness checks.

- [Build igcc on amd64](../docs/AMD64-BUILD.md) or [arm64](../docs/BUILD.md).
- [Read the measured results](../README.md) or [try a small Qt project](../bench/edit/).
- [Source location indexing](locations/) cut the time for eight Qt objects by 1.94% vs exp1 in the amd64 package. [Fresh Qt edits](locations/qt.svg) also compare the complete driver with GCC and Clang. [Expression folding](fold/) saved less than 0.1% on the same workload.
- [Check the function index](STATUS.md) against GCC 14.2.0-19. The notes are in Russian.

## Исследования GCC

В [реестре](STATUS.md) у каждого разобранного определения указаны границы в исходниках GCC, наблюдение и возможное изменение. Для проверки исходного состояния нужен соответствующий архив Debian, а для чтения и проверки сохранённых таблиц достаточно кода проекта. В пакет входят только изменения, подключённые [сценарием сборки](../tools/build-gcc).

| Тема | Где смотреть |
|---|---|
| Сколько времени занимает разбор C++ | [Профили отдельных файлов и Qt](profiles/) |
| Поиск имён и управление областями видимости | [Области видимости](scopes/) и [члены класса](members/) |
| Позиции в исходниках и диагностика | [Номера вместо указателей в libcpp](locations/) |
| Анализ выражений и шаблонов | [Свёртка выражений](fold/) и [подстановка типов](substitution/) |
| Строки исходника и диагностика | [Разбор строк](line-scan/), [лексер](lexer/) и [заметки о файловом буфере](notes/storage.tsv) |
| Страницы памяти и ограничения | [Сборка мусора](gc/) |
| Долгие проверки и предварительный отбор | [Методика](TESTING.md) |

Из корня репозитория можно сверить индекс и сохранённые измерения без сборки компилятора.

~~~sh
python3 -B review/ledger.py
python3 -B review/members/check_filter.py
python3 -B review/fold/stats.py review/fold/fold.json
python3 -B review/fold/evidence.py
python3 -B review/locations/evidence.py
python3 -B review/locations/packages.py
python3 -B review/locations/edits.py
~~~
