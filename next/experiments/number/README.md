# Numeric template arguments in GCC 16.2

[По-русски](#по-русски) · [Raw pairs](results/mac.json) · [Commands](#commands)

**A focused parser win with no reliable Qt speedup.** In the stress case
the median of 20 paired wall-time ratios was 0.85448. The three Qt Creator
sources together had only 31 faster runs out of 60 pairs. For ImageContainer
the median ratio changed from 0.975 in the first series to 1.078 in the second.
Keep this as an experiment.

| Input | Original median, ms | Trial median, ms | Median trial / original | Trial faster |
|---|---:|---:|---:|---:|
| 144,000 numeric arguments | 124.57 | 103.98 | 0.85448 | 20/20 |
| 144,000 type arguments | 78.88 | 78.50 | 0.99193 | 11/20 |
| ChangeStateCommand | 1,099.84 | 1,071.22 | 0.97685 | 13/20 |
| ImageContainer | 1,486.49 | 1,556.98 | 1.03207 | 9/20 |
| InstanceContainer | 1,160.28 | 1,146.35 | 1.00830 | 9/20 |

The ratio column is computed within each pair before taking the median.
The host was macOS arm64, using Apple Clang -O2 -g0 to build GCC targeting
x86-64 Linux. The tested compilers differed by cp/parser.o and the regenerated
compiler checksum. The host link reused the same object order and flags.
Each target invocation compiled one GNU C++20 file to assembly with -O2 -g0.
Each input had one warmup per compiler followed by 12 pairs, then another
warmup and 8 pairs in reverse file order. Compiler order alternated within
each series. Assemblies, dependency files and diagnostic hashes agreed.

[The change](generate.py) applies only at the start of cp_parser_template_argument
in C++17 and later. A CPP_NUMBER can start an expression here. It cannot
start either of the two earlier alternatives, a type-id or a template name.
Their failed tentative parses clear scope, qualifying_scope and object_scope
through cp_parser_global_scope_opt. Rolling back tokens does not restore
these fields. The shortcut keeps that call, then jumps to the original
expression path. A preliminary version omitted the scope reset and was
discarded. All reported results use the version with the reset.

[Focused probes](probe.py) covered 43 valid and 48 invalid cases including
dependent lookup, access, folds, nested closing brackets, numeric suffixes,
macros and a C++14 control. A supplementary comparison selected 447 small
GNU files containing a less-than sign followed by a digit, without preprocessor
directives or custom dg-options. Both compilers accepted 265 and rejected 182.
The same return codes, complete diagnostics and successful assembly were
required. This compares the two compilers directly. DejaGNU expectations,
native Linux speed and runtime behavior remain untested.

## По-русски

**На специально подготовленных числовых аргументах есть выигрыш, для Qt
устойчивого ускорения нет.** В первой строке таблицы 1500 псевдонимов типов
по 96 числовых аргументов. Все 20 пар дали сокращение времени, медиана
парных отношений 0,85448. Контрольная строка с типами дала 11 побед из 20.
На трёх исходниках Qt Creator вариант выиграл 31 пару из 60. Например,
у ImageContainer отношение времени изменилось с 0,975 на 1,078 при повторе.

В C++17 и новее начальный CPP_NUMBER в аргументе шаблона позволяет перейти
к существующему разбору выражения. Раньше в этом случае последовательно
проверялись тип и имя шаблона. При неудаче они очищали три поля области
видимости, а откат токенов не возвращал прежние значения. Поэтому в
[генераторе](generate.py) сохранён вызов cp_parser_global_scope_opt.
Начальную версию без сброса отбросили. Таблица содержит только исправленный
вариант.

На Mac arm64 компилятор для Linux x86-64 собран Apple Clang с -O2 -g0.
Заменён только cp/parser.o и пересчитана контрольная сумма компилятора,
порядок линковки и флаги те же. Исходники GNU C++20 переводились
в ассемблер с -O2 -g0. Две серии по 12 и 8 пар, во второй порядок файлов
обратный. Перед каждой серией для каждого файла прогреты оба варианта,
внутри серии порядок компиляторов чередуется. Сверены хеши ассемблера,
файлов зависимостей и диагностики. В таблице приведены отдельные медианы
времени и медиана отношений внутри пар.

Сравнение прошло на 91 целевой пробе и 447 файлах из тестов GNU. Сверялись
коды возврата, вся диагностика и ассемблер при успехе. Проверялось совпадение
двух сборок. Полный набор DejaGNU, выполнение программ и скорость на Linux
остаются за рамками проверки.

## Commands

Start from the [private cross build](../regions/README.md#reproduce) and
use fresh directories. Set GNU_SOURCE to a full GCC 16.2 source tree including
gcc/testsuite. The source copy inside the cross build omits most tests.

Используй [приватную кросс-сборку](../regions/README.md#reproduce) и свежие
каталоги. Для GNU_SOURCE нужен полный исходный GCC 16.2 с gcc/testsuite.
В рабочей копии кросс-сборки большая часть тестов отсутствует.

~~~sh
n="$PWD/next/experiments/number"
python3 -B -Werror "$n/test_number.py"
mkdir -m 700 "$OUT"
mkdir "$OUT/tmp"
python3 -B "$n/generate.py" "$NEW_CROSS_DIR/src" "$OUT/parser.cc"
TMPDIR="$OUT/tmp" make -C "$NEW_CROSS_DIR/obj/gcc" -f Makefile \
  -f "$n/../specializations/trial.mk" OUT="$OUT" UNIT=parser \
  CXXFLAGS='-O2 -g0' CFLAGS='-O2 -g0' igcc-trial
base="$NEW_CROSS_DIR/obj/gcc/cc1plus"
python3 -B "$n/time_number.py" "$base" "$OUT/cc1plus" "$SYSROOT" "$QMLCOMM" "$OUT/first" --rounds 12
python3 -B "$n/time_number.py" "$base" "$OUT/cc1plus" "$SYSROOT" "$QMLCOMM" "$OUT/second" --rounds 8 --reverse
python3 -B "$n/probe.py" "$base" "$OUT/cc1plus" "$OUT/tmp" --source "$GNU_SOURCE"
~~~

The archive used commands from the original compiler build log. The make
target above provides a shorter rebuild recipe. Keep OUT and NEW_CROSS_DIR
absolute. The timing script expects the same Qt and sysroot layout as
the parent cross experiment.

Для архива команды взяты из журнала исходной сборки компилятора. Выше дан
короткий способ пересборки через существующую цель make. OUT и NEW_CROSS_DIR
должны быть абсолютными путями. Расположение Qt и sysroot прежнее.
