# Which GCC functions should we read next?

**The busiest unreviewed function depends on how the inputs are weighted.** In a snapshot with 935 reviewed entries, `df_insn_rescan` led by sample count. Giving each input equal weight put `cp_parser_postfix_expression` first. [По-русски](#по-русски) · [Code](profile_queue.py) · [Saved profile](qt6-profile-ryzen.json.gz)

The [profile](RYZEN.md) of the amd64 exp2 compiler has **19,745 samples**, four runs of seven Qt inputs, no PCH. One file, `qml-test`, accounts for 9,031 samples. A single large file can dominate the ranking. Use both views.

| Function at that snapshot | Path | Samples | Average share with equal weight for every input |
|---|---|---:|---:|
| `df_insn_rescan` | `gcc/df-scan.cc:1011` | 355 | 0.964% |
| `cp_parser_postfix_expression` | `gcc/cp/parser.cc:8418` | 262 | 1.891% |
| `add_candidates` | `gcc/cp/call.cc:6741` | 221 | 1.159% |

The code below reads the current ledger. Completed entries automatically disappear from the queue.

~~~sh
python3 -B next/review/profile_queue.py --top 10
python3 -B next/review/profile_queue.py --equal --top 10
python3 -B next/review/profile_queue.py --json > queue.json
~~~

### What qualifies as a match?

Only an unqualified identifier with one spelling in the profile and one candidate in the index can match. A parse flag, ambiguous overload, class qualifier, clone suffix or template name keeps it out. These are name-based leads. Inlining can move work into a different symbol. A note counts only for the exact path, lines, identifier, parser flag and body digest. An identical fragment elsewhere remains separate.

This yields 938 candidate names accounting for 10,019 samples. Of the rest, 2,054 were recorded outside the profiled symbols. At 935 manual reviews, 65 of the 938 names had notes, accounting for 3,074 samples. That does not measure time saved, percentage of GCC implemented or percentage of a whole project reviewed.

### Why we keep the raw count separate

The unchanged GCC 16.2 index contains 116,788 candidate ranges, 112,218 distinct byte sequences and 7,087 entries with parser warnings. The parser also accepted **782 single lines** with the shape of a macro assignment to zero, all without a parse flag. For example, `libcpp/directives.cc` lines 3105, 3113, 3161 and 3174 restore or clear a setting using `CPP_OPTION`. Counting these as reviewed functions would inflate progress. The report keeps such matches separately. The predicate is deliberately narrow. It cannot find every parsing issue or prove by itself that every candidate is a macro.

To regenerate the evidence, build the raw [inventory](inventory.py) from the original GCC 16.2 source archive first. With that inventory, run the following. No source text is stored in [the compact index](profile-index.json.gz).

~~~sh
python3 -B next/review/profile_queue.py --inventory build/next/inventory --archive build/next/gcc-16.2.0.tar.xz
python3 -B next/review/test_profile_queue.py
~~~

## По-русски

**Сразу два способа выбрать следующую функцию для ревью.** Первая команда выше показывает, где накопилось больше всего наблюдений. С `--equal` считаем долю внутри каждого файла, затем берём среднее по семи входам. Это важно, потому что один крупный файл дал 9 031 из 19 745 наблюдений. При равных весах на первое место вышел разбор выражений C++, а по общему числу наблюдений лидировал повторный анализ машинных инструкций.

По имени получилось однозначно сопоставить 938 кандидатов, на них пришлось 10 019 наблюдений. В момент, когда в журнале было 935 записей, 65 из этих кандидатов уже имели заметки. На них пришлось 3 074 наблюдения. Это ориентир для выбора работы. Встраивание функций меняет распределение времени по именам. По этим цифрам нельзя оценивать выигрыш в скорости.

**Число 116 788 обозначает фрагменты, выделенные индексатором.** Среди них 112 218 разных последовательностей байтов. Есть 7 087 пометок об ошибках разбора. Отдельно нашли 782 однострочных фрагмента вида `МАКРОС(...) = 0`, у которых индексатор ошибки не заметил. В четырёх местах `libcpp/directives.cc` руками проверили `CPP_OPTION`. Это присваивания поля внутри функции. Такие строки не засчитываем как прочитанные функции. Этот фильтр ловит только один вид подозрительных фрагментов.

Утилита перечитывает [журнал ревью](notes.tsv) на каждом запуске. Учитывает файл, координаты, имя, пометку разбора и контрольную сумму тела. Поэтому одинаковый текст в другом месте автоматически прочитанным не становится.
