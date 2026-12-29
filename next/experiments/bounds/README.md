# When a comparison changes its bound

**Changing just the comparison code produced four different Qt objects in 13 attempts.** A new trace explains three. GCC can turn the integer condition `x < 10` into `x <= 9`. After editing the source to `x <= 10`, changing just the generated operator would leave the old 9. [По-русски](#по-русски)

The [trace](trace.inc) records both operands before C++ genericization and immediately before expansion from GIMPLE. In the [earlier screen](../expression_sites/) we tried the first position per file. This time we tried **every mapped position**, with independent full compilation for each one. The [forced-inline check](../copied_body/) remains enabled.

| Location | Original C++ | GCC before expansion | Result of toggling only the operator |
|---|---|---|---|
| getoperation.cpp, 34 | `count() < 2` | `value <= 1` | Different |
| addkitoperation.cpp, 249 | `count() > 4` | `value > 4` | Different after editing to `>= 4` |
| QtConcurrent, 167 | `i < 10` | `i <= 9` | Different |
| getoperation.cpp, 137 | `i < keys.count() - 1` | Two intermediate values | Different, no literal visible |

The three visible integer boundaries were caught by the proposed filter. It missed the nested subtraction. Five individual positions on the large `settings.cpp` input matched in a separate trial. In 12 small C++20 programs, eight candidates produced different object bytes and **four returned a wrong answer**. The other four byte differences happened to give the expected answer on one input. The [next prototype](../normalize/) repairs the literal cases.

All results are from ig++ exp2 based on GCC 16.2, amd64, `-O0 -g0`. Program execution is confined to the small controlled cases. No candidate is used in a project build. The [reports](results/) record object, diagnostic and dependency hashes. Verify with `python3 -B test_bounds.py` and `python3 -B check_bounds.py`.

## По-русски

**На 13 позициях в файлах Qt четыре объекта разошлись с полной компиляцией.** В двух случаях GCC уже поменял и знак сравнения, и число. В третьем он делает это после правки. Например, `x < 10` равнозначно `x <= 9` для целых чисел. Когда в исходнике появляется `x <= 10`, подставлять другой знак к прежней девятке нельзя.

Записали оба операнда в дереве C++ и перед генерацией кода. Проверка видимых чисел отсекла три случая. На строке 137 в `getoperation.cpp` справа стоит `keys.count() - 1`. На позднем этапе видно только сравнение двух промежуточных значений. В отдельном файле `settings.cpp` все пять проверенных правок дали точное совпадение.

Дополнительно собрали и запустили 12 маленьких программ. Восемь объектов отличались, четыре программы дали неправильный ответ. Для реальных файлов проверяли только объектный код, диагностику и зависимости. [Исправление для явных чисел](../normalize/#по-русски) проверили отдельным экспериментом. В поставку эта логика не входит.
