# Checking the inputs of a single direct lookup

[По-русски](#по-русски) · [Mac report](results/mac.json) · [Commands](#commands)

For a previously unseen method body the cache spent **15.03 ms less** in the
median matched pair on an arm64 Mac. The change affects the validation done
when inserting the result. Looking up a new source key alone took about 0.08 ms
in either version. The compiler time is excluded.

| State | Commands | Original, ms | Readset, ms | Median paired saving, ms | Faster pairs |
|---|---:|---:|---:|---:|---:|
| Empty cache | 4 | 243.76 | 171.88 | 67.14 | 11/12 |
| New header 317 | 4 | 201.07 | 145.54 | 54.59 | 12/12 |
| Restore header 311 | 4 | 184.32 | 134.15 | 50.74 | 12/12 |
| New body +3 | 1 | 55.10 | 41.51 | 13.16 | 11/12 |
| New body +5 | 1 | 52.57 | 37.44 | 15.40 | 12/12 |
| Return to +3 | 1 | 45.85 | 32.86 | 13.43 | 12/12 |

The pooled medians for the 24 new-body pairs were 53.90 and 38.92 ms. The
median paired saving is computed independently. There are only two distinct
new body edits, each measured twelve times in alternating order.

* [checks.py](checks.py) parses each depfile once. After observing the entire
  ordered search log it reuses a successful regular-file identity only if the
  depfile path passed to stat has **exactly the same byte spelling**. It stats
  other spellings, including aliases. All observations die at the end of the
  inspection. The caller must keep the complete tree and toolchain stable.
  No pooling with the separate [batch experiment](../batch/) occurs.
* Regular files are read unbuffered. The [C11 helper](scan.c) scans explicit
  lengths, including embedded NUL bytes. It uses memchr to find possible
  matches and compares all bytes of the same three unsupported directives as
  [direct.py](../direct.py). SHA-256, aliases, missing paths, PCH refusal,
  file identity checks and the once-only collision check after UTF-8 BOM
  removal are retained. All limits of the [parent trial](../README.md) apply.
* [measure.py](measure.py) compares two implementations of direct.get and
  direct.put on the same four Qt Creator commands. It compiles each state
  independently, including seven traced misses and fifteen fresh controls.
  Each pair reads the same private seed cache. Misses write into two empty
  staging directories. Their complete file trees must match byte for byte.
  Only then is the original seed advanced outside the measurement. New body
  and active-header misses must happen before inspection. Insertion performs
  the single check on that path.
* Timings contain just get and put, including insertion writes. They exclude
  creating keys, running compilers, loading the compiler output, restoring
  files to the build, checking results and preparing directories. The Mac
  compiler targets x86-64 Linux assembly. No overall build speedup can be
  inferred from this timing. Cache consistency checks assume trusted local
  inputs. The compiler products and path-bearing logs remain private.

## По-русски

На двух новых правках тела метода медиана времени работы кеша сократилась
с **53,90 до 38,92 мс**. Медиана разностей внутри пар составила 15,03 мс.
Вариант выиграл в 23 из 24 пар. Это 12 повторов каждой из двух правок,
с чередованием порядка. Поиск записи с новым ключом и так занимает около
0,08 мс. Основная экономия возникает при проверке входов перед записью.

В таблице выше приведены медианы для Mac arm64 с генерацией ассемблера
Linux x86-64. Первая сборка, правка и возврат заголовка включают четыре
команды, правки тела и его возврат — одну. Столбцы дают время исходного
и нового вариантов, медиану парных разностей в мс и число выигранных пар.

* Проверка разбирает файл зависимостей один раз. Для обычного файла
  повторное обращение за атрибутами пропускается лишь при точном совпадении
  байтов пути, передаваемого stat. Для остальных имён выполняется stat.
  Сведения живут только внутри одной команды и одной проверки. Нужна
  неизменность дерева и инструментария. С отдельным опытом batch эту
  оптимизацию не объединяли.
* Чтение выполняется без промежуточного буфера Python. Функция на C11 ищет
  возможные начала трёх неподдерживаемых конструкций и проверяет их целиком,
  включая случаи после нулевого байта. Сохранены SHA-256, порядок путей,
  проверка отсутствующих файлов, ссылок, заголовков PCH, идентичности
  открытого файла и дубликатов после удаления BOM. Действуют все ограничения
  [исходного опыта](../README.md).
* Для четырёх команд Qt Creator получены 15 свежих контрольных результатов
  и семь компиляций с трассировкой при промахах. Оба варианта видят одну
  историю кеша, запись при промахах идёт в два пустых каталога. Все файлы
  должны побайтно совпасть. Только после завершения пар обновляется
  исходный кеш. При правке тела и активной ветки заголовка промах происходит
  до проверки входов. Во время записи они проверяются один раз.
* Измерены только get и put с записью в кеш. Расчёт ключей, запуск компилятора,
  чтение его результатов, восстановление выходных файлов в сборку, сравнения
  и подготовка каталогов в замер не входят. По цифрам нельзя судить об ускорении
  всей сборки. Журналы с путями и результаты компиляции остаются в приватном каталоге.

## Commands

From the repository root use Python 3.11+, a C11 compiler and the same paths
as [the parent](../batch/LIVE.md#commands). NEW must be a fresh path under an
existing private directory. Use --cc clang-19 if needed. For separate private
Qt headers add --private "$PRIVATE" to measure.py.

Запускай из корня с Python 3.11+, компилятором C11 и [прежними путями](../batch/LIVE.md#commands).
Для NEW нужен новый путь внутри существующего приватного каталога. Можно
выбрать компилятор через --cc clang-19. Для отдельно распакованных приватных
заголовков Qt добавь --private "$PRIVATE" к measure.py.

~~~sh
b=next/experiments/regions/readset
python3 -B -Werror -m unittest discover -s "$b"
python3 -B "$b/verify_readset.py"
~~~

### Mac

~~~sh
b=next/experiments/regions/readset
python3 -B "$b/measure.py" "$NEW_CROSS_DIR/obj/gcc/cc1plus"   "$NEW_CROSS_DIR/trace/cc1plus" "$QMLCOMM" "$NEW" --sysroot "$SYSROOT" --frozen --rounds 12 &&
python3 -B "$b/verify_readset.py" "$NEW/report.json"
~~~

### Debian 13 amd64

~~~sh
b=next/experiments/regions/readset
python3 -B "$b/measure.py" /usr/lib/igcc/toolchains/16/bin/g++   "$TRACE/cxx" "$QMLCOMM" "$NEW" --frozen --rounds 12 &&
python3 -B "$b/verify_readset.py" "$NEW/report.json"
~~~

Pass --parent "$DIRECT_JSON" to the verifier when the regular direct trial
used identical binaries, flags and paths to source headers.

Для дополнительной сверки добавь --parent "$DIRECT_JSON" к проверке, если
в исходном прямом опыте совпадали бинарные файлы, параметры и пути заголовков.
