# Record the assembly witness during the first compilation

**Two warm edits took 37.146 s versus 42.206 s for the existing driver.**
After charging the first recording and plugin build, the three compilations
essentially tied at 63.212 s and 63.254 s. One trial per edit cannot establish
a repeatable gain for the entire sequence. [По-русски](#по-русски)

Private GNU GCC 16.2 x86-64 experiment for Qt Creator 16.0.1 `settings.cpp` at
`-O0`, without PCH. It requires the pinned fixture, existing standalone toolchain
and the [traced driver](../varasm/README.md). Use trusted, private, frozen paths.
The output directory must not exist.

```sh
d=next/experiments/asmcache/prepared
python3 -B -Werror -m unittest discover -s "$d"
python3 -B -Werror "$d/prepare.py" /work/ide.tar.gz /work/varasm/cxx /work/prepared-new --rounds 2
```

One traced `-S` records the assembly, GIMPLE frames, source spans and constant
pool events. GCC then assembles this output. The selector uses only A. The same
plugin binary reads a bounded table of function numbers and actions at replay.
Each edit starts from A. The second round reverses the edit and control order.
A mismatched function, retained body, gap, object, assembly, dependency file,
diagnostic or exit status invalidates the experiment. This proves only the
two fixed edits.

`prepared.json` contains the plugin build time, first recording, edit trials
and wall time. `total_ns` includes local checks. Separate stock GCC controls
(`-c` and `-S`) establish correctness outside candidate timings.
`direct_ns` measures the ordinary object compile. Include `plugin_ns` once
when evaluating a fresh setup. Measure the recording surcharge as A's
`total_ns - direct_ns`. Keep the raw witness and snapshots private.

### First measured run

| Work | Ordinary object, s | Recording or replay, s |
|---|---:|---:|
| Build the shared plugin once | — | 0.606 |
| A, original source | 21.048 | 25.460 |
| B, loop comparison | 21.087 | 18.601 |
| C, loop comparison and returned enum | 21.119 | 18.545 |
| A, both edits and setup | **63.254** | **63.212** |

The comparator is the installed GCC 16.2 driver at
`/usr/lib/igcc/toolchains/16/bin/g++` using the ordinary compile path. The [earlier trial](../varasm/SELECTIVE.md) needed 23.362 s
after A had already been saved. In this run the difference between recording
A and an ordinary object was 4.412 s. Including the plugin adds up to a 5.018 s
initial cost. B and C together saved 5.060 s. The 42 ms balance is too small
to separate from run-to-run noise.

The full validation harness, including separate control compilations,
took 189.051 s. These numbers describe an experiment on a pinned fixture.
The [GIMPLE comparison counterexamples](../../functions/) still apply.

### Check a private run

Record a trusted SHA-256 of the private report when it is created. The
exporter checks counts, order, timings and recorded receipts. It neither
opens the source tree nor repeats the compilation. Only fixed numeric
fields can leave the private report. The scanner checks both algorithms
against the sealed function table and reports a pair in each order.

~~~sh
python3 -B -Werror "$d/report.py" /work/prepared-new/prepared.json --sha256 "$trusted_sha"
python3 -B -Werror "$d/scan.py" /work/prepared-new --report-sha256 "$trusted_sha"
~~~

On the saved 80,222,819-byte assembly file, the literal prefix search took
0.251 and 0.256 s. The original search took 1.438 and 1.432 s. Both produced
the same 245,656-byte table for 30,706 functions and 136,228 events. The
roughly 5.7× speedup applies to this one step of preparing A. With
`--fast-scan`, a concurrent assembler can hide some of the difference.

The [live parser study](live/) tests whether the parser can also stay alive.
Keep those runs separate when comparing the cost of a fresh process.

The independent `lazy_pool.py` experiment delays allocation of an RTX lookup
table until the first insert. Compare two fresh relinks in the private build
environment. It has no instrumentation and cannot replace the traced driver.

```sh
JOBS=2 python3 -B "$d/lazy_pool.py" /work /work/pool-base --build --base
JOBS=2 python3 -B "$d/lazy_pool.py" /work /work/pool-lazy --build
```

## По-русски

Опыт для одного файла Qt Creator без PCH. Команды выше требуют изолированной
среды GNU 16.2 x86-64 и новых каталогов. При первой сборке A за один запуск
`-S` сохраняются ассемблерный текст, GIMPLE, границы функций и события пула
констант. Один плагин читает таблицу решений, полученную до создания правок.
Для B и C используется один и тот же снимок A. Во втором круге порядок меняется.
При расхождении тела, промежутка, порядка функций или любого результата
компиляции опыт завершается отказом.

Для полной стоимости складывай `plugin_ns`, `baseline.total_ns` и
`total_ns` повторов. Сравни с суммой `direct_ns`. Независимые вызовы GCC
для проверки объекта и ассемблера входят только в общее время стенда.
Исходные снимки и сырые трассы остаются локальными. Вариант `lazy_pool.py`
проверяет отдельно, можно ли отложить создание таблицы констант RTL до
первой вставки.

### Первый замер

| Этап | Обычный объект, с | Снимок или повтор, с |
|---|---:|---:|
| Разовая сборка плагина | — | 0,606 |
| A, исходный файл | 21,048 | 25,460 |
| B, сравнение в цикле | 21,087 | 18,601 |
| C, сравнение и возвращаемое значение | 21,119 | 18,545 |
| A, обе правки и подготовка | **63,254** | **63,212** |

База сравнения здесь — обычный запуск `/usr/lib/igcc/toolchains/16/bin/g++` версии 16.2. В [прошлом
опыте](../varasm/SELECTIVE.md) дополнительная подготовка уже после сохранения
A заняла 23,362 с. Сейчас первая сборка вместе с плагином обошлась на 5,018 с
дороже обычной. Две следующие заняли 37,146 с против 42,206 с и вернули
5,060 с. Осталось всего 42 мс разницы за всю серию. При одном запуске каждой
правки это легко объяснить разбросом времени.

Весь проверочный запуск вместе с контрольными компиляциями занял 189,051 с.
Совпадение распечаток GIMPLE [не гарантирует одинаковый код](../../functions/).

К установке компилятора эти опыты не подключены. Для проверки частного
отчёта зафиксируй его SHA-256 сразу после записи. Команды из раздела
**Check a private run** сверяют числа в отчёте и сравнивают две реализации
выбора функций с сохранённой таблицей. В выводе остаются только числовые
поля. Сырые данные по-прежнему храни локально.

На сохранённом ассемблерном тексте в 80 222 819 байт поиск по префиксу
занял 0,251 и 0,256 с. Прежний вариант занял 1,438 и 1,432 с. Для 30 706
функций и 136 228 событий оба выдали одинаковые 245 656 байт таблицы.
Ускорение примерно в 5,7 раза относится к этому шагу подготовки A.
При одновременном запуске ассемблера часть выигрыша `--fast-scan` может
уже скрываться за его работой.

[Отдельный опыт с живым парсером](live/) проверяет, как совместить повторное
использование заголовков с этим снимком.
