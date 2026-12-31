# Early rejection in long C++ method overload sets

**A class with 2,048 overloads compiled 9.6–17.5% faster in two local
screens. Short lists showed no consistent gain.** The experiment remains
outside the default compiler. These are synthetic `cc1plus` measurements
on macOS arm64 targeting Linux x86-64.

## Why look here?

During `add_method` in GCC 16.2 `gcc/cp/class.cc`, the compiler compares
the new member against prior overloads. A generated class containing
2,048 distinct declarations of one method name required 2,096,128
candidate comparisons. The [nine Qt inputs](../qtscreen/) in a separate
counter build exercised 361,584 calls and 522,501 candidate comparisons.
The largest observed loop visited 53 candidates. Of 310,533 calls to
`compparms`, only 2,910 found matching parameter lists. The instrumented
overload loop occupied about 0.17% of that Qt run including counters.
The results for thousands of overloads therefore have limited predictive
value for this workload.

## Which comparisons can be skipped?

- The [generator](generate.py) changes the initial iterator of the
  existing `add_method` loop. It tests for at least eight **existing**
  candidates. The test stops after eight nodes. The first eight methods
  of a new overload set still use the full loop.
- Ordinary implicit-object methods use a `METHOD_TYPE` whose leading
  argument is the object. The proof skips that slot, walks an identical
  prefix of explicit parameter types, then checks the first differing
  types. Two distinct non-null canonical types force the strict
  `same_type_p` check in `compparms` to reject the pair when canonical
  comparison is active and runtime checking is disabled.
- The proof stops at the first uncertain pair. The original iterator
  resumes **at that candidate** with the full overload chain intact.
  No result is stored across calls. The code excludes constructors,
  destructors, conversion operators, using declarations, member templates,
  static and explicit-object functions, and avoids the shortcut during
  template processing or after a prior error.
- The related [first-parameter experiment](../firstparam/) operates on
  `duplicate_decls` in `decl.cc`. This trial keeps that code unchanged.
  Both approaches still have quadratic worst-case complexity.

## Paired measurements

Each entry is median elapsed trial/control within individual pairs.
Values below 1 are faster. The original and modified paths run in one
image. The A/A control selects the original path on both sides. The
[shared runner](../parmtail/paired.py) checks mode markers and compares
the emitted assembly, diagnostics and dependencies.

| Input | A/B, 8 pairs | A/A, 8 pairs | A/B, 12 pairs, second seed |
|---|---:|---:|---:|
| 2,048 distinct first argument types | 0.8645 (7/8) | 1.0179 | 0.8917 (11/12) |
| One shared first argument, 2,048 distinct second arguments | 0.8245 (8/8) | 0.9880 | 0.8581 (12/12) |
| 2,048 const methods | 0.9043 (8/8) | 0.9699 | 0.8565 (12/12) |
| Sets of 2 | 1.0160 | 1.0008 | 1.0140 |
| Sets of 8 | 0.9904 | 0.9978 | 1.0063 |
| Sets of 32 | 1.0121 | 0.9924 | 0.9977 |

The second seed also covered 2,048 type aliases at 0.8765 (12/12).
At 1,024 overloads the distinct and common-prefix cases measured 0.8617
and 0.9217 (both 8/8). At 128 or 512, results were less consistent.

Each short-list input spreads 2,048 declarations across multiple names.
A separate 24-pair check gave the following elapsed ratios.

| Overloads per name | A/B | A/A |
|---|---:|---:|
| 2 | 0.9990 (14/24) | 0.9993 (12/24) |
| 8 | 1.0126 (8/24) | 0.9857 (14/24) |
| 32 | 1.0000 (12/24) | 1.0000 (12/24) |

The eight-method case may pay for the threshold test. This is an open
regression risk. A [focused comparison](check.py) of 12 valid and invalid
cases matched unmodified GCC and both selectors, including a duplicate
at the far end of a list, a shared first parameter, aliases, a using
declaration, an explicit object and recovery after a previous error.

## Reproduce

Use the [native workspace](../../BUILD.md) and run in this directory.

~~~sh
out=$(mktemp -d "$work/methodset.XXXXXXXX")
bash build "$work" "$out/probe" probe
img="$out/probe/cc1plus"
python3 -B run.py "$img" "$out/ab" --rounds 8 --seed 162053
python3 -B run.py "$img" "$out/aa" --rounds 8 --seed 162053 --negative
python3 -B run.py "$img" "$out/repeat" --rounds 12 --seed 162054 --cases \
  distinct-2048 prefix-2048 const-2048 alias-2048 short-1 short-2 short-4 short-8 short-16 short-32
python3 -B run.py "$img" "$out/wide" --rounds 8 --seed 162055 --cases \
  distinct-128 distinct-512 distinct-1024 prefix-128 prefix-512 prefix-1024
python3 -B run.py "$img" "$out/short" --rounds 24 --seed 162056 --cases short-2 short-8 short-32
python3 -B run.py "$img" "$out/shortaa" --negative --rounds 24 --seed 162056 --cases short-2 short-8 short-32
python3 -B check.py "$work/native/optimized/gcc/cc1plus" "$img"
GCC16_SOURCE="$work/src-igcc" python3 -B test_methodset.py
~~~

## По-русски

Если в классе уже восемь перегрузок, эксперимент пытается сразу отвергнуть
заведомо разные списки аргументов. Неявный объект метода пропускается.
При первом сомнительном сравнении GCC продолжает обычный цикл с того
же элемента. Для 2 048 перегрузок выигрыш повторился даже при одинаковом
первом параметре. На коротких списках стабильной пользы нет. Для восьми
методов есть риск замедления. В девяти файлах Qt самый длинный
проверенный список содержал 53 кандидата. Эксперимент пока оставляем
отдельно от основного компилятора.
