# Assembling part of one Qt Creator file

**3.30× on the assembler stage of the same edit run twice.**
Charging the original assembly and 1.3470 s of preparation gives **1.32×**
for those three passes on one amd64 host. The compiler and the assembler
already overlap in the [late experiment](late/). These figures cannot be
multiplied by its speedup or subtracted directly from the build time.
[По-русски](#по-русски)

| Pass in seconds | Full | Reuse |
|---|---:|---:|
| A including preparation | 2.0161 | 3.3631 |
| B, reuse first | 2.0048 | 0.5912 |
| B, full first | 2.0109 | 0.6267 |
| Both passes on B | 4.0157 | 1.2179 |
| A and both passes on B | 6.0318 | 4.5811 |

A is Qt Creator 16.0.1 `src/plugins/lua/bindings/settings.cpp`. B changes
the loop comparison on line 403 from `<=` to `<`. GCC 16.2 produced the
assembly listings once per revision at `-O0` without PCH or debug info.
Both timed repeats use the same B listing, with the order reversed.
The [numeric transcript](../results/qt-sections-amd64.json) records
nanoseconds. The whole experiment took 94.9351 s including archive extraction,
listing generation, both alternatives and independent full compilations.

### What changed

1. Assemble A normally. Keep the ordinary `.text` section and its associated
   data in a smaller input. Omit separate function sections and their
   exception tables. Preserve common storage declarations. Reassemble and
   require identical ordinary instructions, relocation targets, offsets,
   kinds, addends and compatible unwind data for the selected function.
2. Accept only the known loop change. Compare everything outside that
   function byte for byte. A has 80,222,819 bytes. The runner requires B
   to be 18 bytes shorter. Of B's 80,222,801 bytes, 18,767,509 reach GNU as
   during reuse. The assembler regenerates **all ordinary instructions**,
   including local calls across the edited function.
3. Check all 11,152 ordinary code relocations. Adjust symbol positions,
   relocation fields, unwind data and file offsets using the verified A
   layout. The selected function shrinks by three bytes, ordinary `.text`
   by two and the file by eight to 28,144,224. Two tiny probes
   distinguish 64-byte declared memory alignment from the observed eight-byte
   file alignment. Every inferred starting offset must match A.
4. Write and read back the private candidate. Each repeat must match a full
   assembly of B. The runner also requires fresh ordinary `-c` builds of A
   and B with identical objects and dependencies, successful status and
   clean diagnostics. Unexpected input or a mismatch ends the trial. The
   runner never delivers an object to a build.

The candidate column includes extraction, partial assembly, validation,
layout and private staging. The full column includes writing the listing,
invoking the compiler driver for assembly and reading the object. The
independent `-c` checks sit outside those columns. The trial measures a
component of the pipeline and provides no timing for a clean project build.

### Verify or repeat

From the repository root, run the offline checks with Python 3.11 or later.
They check hashes, field types, counts, ordering and time accounting. The
tests exercise 1,200 synthetic layouts and reject changed references.
These checks cannot establish object equality without the original builds.

~~~sh
d=next/experiments/asmcache/prepared/live/one
python3 -B -Werror "$d/check_sections.py"
python3 -B -Werror "$d/test_qt_sections.py"
~~~

For a new measurement use Linux amd64, the GCC 16.2 driver at
`/usr/lib/igcc/toolchains/16/bin/g++`, GNU as, Qt 6 headers and moc, and the
[listed inputs and archive](../../../README.md#files). Set
`QT_CREATOR_TAR` to that archive. Run one measurement at a time. The verification
command below accepts all four JSON lines of stdout, rejects extra fields
and creates a new numeric report. Its structural checks target the recorded
GNU layout, so a different toolchain can require a separate review.

~~~sh
(
  set -eu
  d=next/experiments/asmcache/prepared/live/one
  out=$(mktemp -d)
  python3 -B -Werror "$d/qt_sections.py" "$QT_CREATOR_TAR" "$out" --rounds 2 > "$out/run.jsonl"
  python3 -B -Werror "$d/check_sections.py" --capture "$out/run.jsonl" --output "$out/numbers.json"
  printf '%s\n' "$out/numbers.json"
)
~~~

## По-русски

**В двух повторах одной правки этап ассемблирования ускорился в 3,30 раза.**
Если включить исходное ассемблирование и 1,3470 с подготовки, за три прохода
получается **1,32 раза** на одном компьютере amd64.
В [опыте с поздним возобновлением](late/) компилятор и ассемблер уже работают
одновременно. Перемножать ускорения или вычитать эту экономию из общего
времени сборки нельзя.

| Этап в секундах | Полный | С повторным использованием |
|---|---:|---:|
| A с подготовкой | 2,0161 | 3,3631 |
| B, сначала с повторным использованием | 2,0048 | 0,5912 |
| B, сначала полный | 2,0109 | 0,6267 |
| Оба прохода по B | 4,0157 | 1,2179 |
| A и оба прохода по B | 6,0318 | 4,5811 |

A — исходный файл `src/plugins/lua/bindings/settings.cpp` из Qt Creator
16.0.1. В B сравнение в цикле на строке 403 изменено с `<=` на `<`.
GCC 16.2 один раз сгенерировал ассемблерный текст каждой редакции с
`-O0`, без PCH и отладочной информации. Для обоих повторов взяли один
текст B и поменяли порядок запусков. В [отчёте](../results/qt-sections-amd64.json)
время указано в наносекундах. Весь опыт занял 94,9351 с вместе с распаковкой,
генерацией листингов, обоими вариантами и полными контрольными компиляциями.

### Как это работает

1. Собираем A полностью. Для повторного прохода оставляем основную секцию
   `.text` и нужные данные. Убираем отдельные секции функций и их таблицы
   исключений, сохраняем объявления общей памяти. Проверяем совпадение всех
   инструкций основной секции, целей, смещений, типов и добавок релокаций,
   а также совместимость данных раскрутки стека выбранной функции.
2. Принимаем только известное изменение цикла. За пределами функции каждый
   байт должен совпасть. В A было 80 222 819 байт, у B проверяем уменьшение
   на 18 байт. При повторном использовании из 80 222 801 байта B в GNU as
   передаём 18 767 509. Он заново собирает **все инструкции основной секции**, включая локальные
   вызовы через границу изменённой функции.
3. Проверяем все 11 152 релокации основного кода, пересчитываем позиции
   символов, поля релокаций, данные раскрутки стека и смещения секций по
   проверенной раскладке A. Функция уменьшилась на три байта, основная `.text`
   на два, весь объект на восемь до 28 144 224.
   Два маленьких примера показали, что при заявленном выравнивании в памяти
   на 64 байта смещение в файле выравнивается на восемь. Все рассчитанные
   позиции должны точно воспроизводить A.
4. Записываем и читаем результат в отдельном временном каталоге. Каждый
   повтор сверяем с полным ассемблированием B. Ещё раз компилируем A и B
   обычной командой `-c` и требуем совпадения объектов и зависимостей,
   успешного завершения и отсутствия диагностик. При расхождении или
   неизвестном входе опыт останавливается. Объект в проект не попадает.

Время повторного использования включает выделение изменённой функции,
ассемблирование, внутренние проверки, пересчёт смещений, запись и чтение.
Время полного прохода включает запись листинга, вызов ассемблера через
драйвер компилятора и чтение объекта. Отдельные контрольные компиляции
`-c` в эти столбцы не входят. Скорость чистой сборки проекта здесь не измеряли.

### Как проверить и повторить

Из корня репозитория запусти проверку на Python 3.11 или новее. Она проверяет
хеши, типы полей, счётчики, порядок прогонов и расчёт времени. Тесты
прогоняют 1 200 моделей размещения секций и отбрасывают изменённые ссылки.
Для подтверждения совпадения байтов нужно повторить сами сборки.

~~~sh
d=next/experiments/asmcache/prepared/live/one
python3 -B -Werror "$d/check_sections.py"
python3 -B -Werror "$d/test_qt_sections.py"
~~~

Для нового замера нужны Linux amd64, GCC 16.2 по пути
`/usr/lib/igcc/toolchains/16/bin/g++`, GNU as, заголовки Qt 6, moc и
[зафиксированный набор входных файлов](../../../README.md#files). Укажи путь
к архиву в `QT_CREATOR_TAR`. Запускай замеры по одному. После сборок проверяющий
скрипт прочитает четыре строки JSON из стандартного вывода, отклонит лишние
поля и создаст новый числовой отчёт. Проверка рассчитана на наблюдавшуюся
раскладку GNU. С другими версиями инструментов её нужно сверить отдельно.

~~~sh
(
  set -eu
  d=next/experiments/asmcache/prepared/live/one
  out=$(mktemp -d)
  python3 -B -Werror "$d/qt_sections.py" "$QT_CREATOR_TAR" "$out" --rounds 2 > "$out/run.jsonl"
  python3 -B -Werror "$d/check_sections.py" --capture "$out/run.jsonl" --output "$out/numbers.json"
  printf '%s\n' "$out/numbers.json"
)
~~~
