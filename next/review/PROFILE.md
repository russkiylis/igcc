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

This leaves **937 candidate names accounting for 9,995 samples**. Another 2,054 samples fell outside the profiled symbols. An earlier queue had 938 names and 10,019 samples. We excluded 24 observations of `ggc_internal_alloc_`. GCC 16.2's `gcc/Makefile.in` puts `ggc-none.o` into the driver (line 1318) and `ggc-page.o` into the compiler (line 1415). The profile covers `cc1plus`. The index found the driver's stub but missed the compiler's [conditional definition](../../compiler/exp2/gcc/ggc-page.cc#L1381-L1393) under that spelling. We leave the samples unassigned. The raw profile and definition index are unchanged.

At the original snapshot with 935 reviews, 65 candidate names had notes, covering 3,074 samples. This only helps select what to inspect next. It does not measure time saved.

### Why we keep the raw count separate

The unchanged GCC 16.2 index contains 116,788 candidate ranges, 112,218 distinct byte sequences and 7,087 entries with parser warnings. The parser also accepted **782 single lines** with the shape of a macro assignment to zero, all without a parse flag. For example, `libcpp/directives.cc` lines 3105, 3113, 3161 and 3174 restore or clear a setting using `CPP_OPTION`. Counting these as reviewed functions would inflate progress. The report keeps such matches separately. The predicate is deliberately narrow. It cannot find every parsing issue or prove by itself that every candidate is a macro.

To regenerate the evidence, build the raw [inventory](inventory.py) from the original GCC 16.2 source archive first. With that inventory, run the following. No source text is stored in [the compact index](profile-index.json.gz).

~~~sh
python3 -B next/review/profile_queue.py --inventory build/next/inventory --archive build/next/gcc-16.2.0.tar.xz
python3 -B next/review/test_profile_queue.py
~~~

## По-русски

**Сразу два способа выбрать следующую функцию для ревью.** Первая команда выше показывает, где накопилось больше всего наблюдений. С `--equal` считаем долю внутри каждого файла, затем берём среднее по семи входам. Это важно, потому что один крупный файл дал 9 031 из 19 745 наблюдений. При равных весах на первое место вышел разбор выражений C++, а по общему числу наблюдений лидировал повторный анализ машинных инструкций.

Сейчас однозначно сопоставлены 937 кандидатов и 9 995 наблюдений. В прежней очереди было 938 имён и 10 019 наблюдений. Из неё исключили 24 попадания в `ggc_internal_alloc_`. В профиле измеряли `cc1plus`, а индекс под этим именем нашёл только реализацию для драйвера в `ggc-none.cc`. В компиляторе подключается `ggc-page.o`. Из-за условной компиляции индекс пропустил [другое написание функции](../../compiler/exp2/gcc/ggc-page.cc#L1381-L1393). Эти 24 наблюдения оставили без привязки. Исходные данные не меняли. Доля просмотренных функций в профиле помогает выбрать следующую задачу. По ней нельзя предсказать ускорение.

**Число 116 788 обозначает фрагменты, выделенные индексатором.** Среди них 112 218 разных последовательностей байтов. Есть 7 087 пометок об ошибках разбора. Отдельно нашли 782 однострочных фрагмента вида `МАКРОС(...) = 0`, у которых индексатор ошибки не заметил. В четырёх местах `libcpp/directives.cc` руками проверили `CPP_OPTION`. Это присваивания поля внутри функции. Такие строки не засчитываем как прочитанные функции. Этот фильтр ловит только один вид подозрительных фрагментов.

Утилита перечитывает [журнал ревью](notes.tsv) на каждом запуске. Учитывает файл, координаты, имя, пометку разбора и контрольную сумму тела. Поэтому одинаковый текст в другом месте автоматически прочитанным не становится.
