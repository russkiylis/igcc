# How much work does the class lookup shortcut remove?

**On nine Qt Creator inputs, the shortcut can avoid 1,537,600 calls to
`lookup_member` and 15,711,203 visits to entries in the field list.**
GCC 16.2 performed both original searches for every prediction in this
experiment. Both returned empty for all 768,800 predicted misses. This
result is specific to the inputs checked here. The test compiler keeps
the original answer and is unsuitable for timing the optimization.

## What the counters measure

[The probe](generate.py) instruments the same guard as
[the earlytypes experiment](../earlytypes/generate.py), in the two-argument
`get_class_binding` only. The control and probe run on macOS arm64
targeting Linux x86-64. All 9 Qt inputs and 30 generated inputs matched
in assembly, dependencies and diagnostics after removing the counters.
[Saved counts](mac.json) contain no source text or build paths.

| Qt input | Predictions checked | Avoided calls | Net field visits saved |
|---|---:|---:|---:|
| state | 80,416 | 160,832 | 1,499,959 |
| image | 85,552 | 171,104 | 1,572,050 |
| instance | 78,631 | 157,262 | 1,396,782 |
| **Original three** | **244,599** | **489,198** | **4,468,791** |
| node | 106,138 | 212,276 | 2,646,276 |
| values | 82,979 | 165,958 | 1,554,258 |
| children | 81,448 | 162,896 | 1,505,085 |
| events | 88,825 | 177,650 | 2,527,366 |
| preview | 83,577 | 167,154 | 1,505,639 |
| information | 81,234 | 162,468 | 1,503,788 |
| **Additional six** | **524,201** | **1,048,402** | **11,242,412** |

Of 2,023,043 calls to the two-argument function, 284,957 stopped at the
base-class guard. Other guards restrict the test to an open, incomplete
class with the expected main variant and base information, with modules
disabled and conversion operators excluded. The trial entered the list
walk 795,358 times. It had to defer 26,558 of these attempts to normal
lookup.

GCC normally asks for a type and then a value. For predicted misses,
`fields_linear_search` visited 33,894,672 entries. The proof itself
visited 18,183,469 field entries **including failed proofs**. Their
difference gives the net reduction. The original member-function vector
search runs only on the value path. Both versions visited exactly
5,679,355 vector entries. These counters cover the two linear search
routines, excluding other work such as overload resolution and code
generation. The six size bins in the data count successful proofs by
total entries inspected, including the member vector.

The [original three x86-64 timings](../earlypaired/) and
[additional six](../qtscreen/#native-x86-64-result-for-class-lookup)
came from an independent timing comparison in one image without these counters.
The longest input `node` saved slightly more field visits than `events`.
Using the first [Mac census](../qtscreen/results/mac-census.json), that
is about 0.63 million visits saved per second of compiler CPU on `node`
versus 2.31 million on `events`. This difference is consistent with
the smaller relative elapsed gain on x86-64 for `node` (0.16% versus
0.67%). Visits have different costs. These counts alone do not establish
how much runtime each operation costs on x86-64.

## Size and inheritance

Each generated file contains an empty `Parent` and a class with `n`
distinct field, method or alias names. The only change in its paired
case is one public base, `struct Class : Parent`.

| Declarations | Fields or aliases, fewer visits | Methods, fewer visits | Any form with one base |
|---:|---:|---:|---:|
| 0 | 0 | 0 | 0 |
| 32 | 528 | 1,056 | 0 |
| 256 | 32,896 | 65,792 | 0 |
| 1,024 | 524,800 | 1,049,600 | 0 |
| 4,096 | 8,390,656 | 16,781,312 | 0 |

These inputs save `n(n+1)/2` visits for fields and aliases and twice that
for methods. The remaining proof still walks a growing list, so this
optimization retains quadratic cost on wide classes. Even one empty
base disables the proof for the derived class. The one remaining
successful prediction in each derived input belongs to `Parent`.

## Reproduce

Use the [native workspace](../../BUILD.md) and the pinned
[Qt inputs](../qtscreen/). Run from this directory.

~~~sh
out=$(mktemp -d "$work/bindingcounts.XXXXXXXX")
bash build "$work" "$out/base" base
bash build "$work" "$out/probe" probe
python3 -B study.py "$out/base/cc1plus" "$out/probe/cc1plus" "$out/counts.json" \
  --source "$qmlcomm" --private "$private"
GCC16_SOURCE="$work/src-igcc" python3 -B test_bindingcounts.py
~~~

The [shared runner](../scopewalk/observe.py) supports a cross frontend
with `--sysroot "$sysroot"`. Omit `--private` when the private QtCore
headers are already there. This probe requires the unmodified GCC 16.2
name lookup source, including in a tree with changes to other files.

## По-русски

В строящемся классе GCC обычно ищет имя два раза, как тип и как значение.
Если один проход доказывает отсутствие имени, оба вызова можно пропустить.
На девяти файлах Qt Creator проверили все 768 800 таких предсказаний
обычным поиском GCC. Во всех случаях ответ совпал. С учётом затрат
на неудачные попытки осталось на 15,7 млн меньше посещений элементов
списка полей. По вектору методов экономии нет.

На больших классах разница существеннее. Для 4 096 уникальных полей
удалось бы избежать 8,39 млн посещений. С одной пустой базой выигрыш
исчезает, потому что поиск в базовых классах оставлен без изменений.
Стоимость обхода по мере роста класса пока остаётся квадратичной.
Прямые замеры времени выполнялись отдельно, без этих счётчиков.
