# Direct conversion of integer constants

**No Qt speedup in the initial screen.** Keep this experiment outside the compiler build.

In GCC 16.2, `fold_convert_loc` checks for matching types, invalid arguments
and changes of address space before dispatching an `INTEGER_CST`. For the
integer, enum, Boolean, offset, bit-precise integer, pointer and reference
destinations already handled by this branch, `fold_convert_const` repeats
type tests before calling `int_const_convert`. The trial calls the latter
directly, preserving the overflow flag based on the original type and the
existing null-result fallback.

Generate a one-line patch with a pristine, SHA-256-pinned source tree.

~~~sh
python3 -B generate.py "$GCC16_SOURCE" "$OUT/intconv.patch" --diff
~~~

Apple Clang compiled both copies of `fold-const.cc` at `-O2 -g0` for an
arm64 Mac hosting the exp2 Linux x86-64 cross compiler. The original objects
were linked with each replacement before `libbackend.a`, regenerating
the compiler checksum. Disassembly showed the expected new call and an
increase of two instructions in the `fold_convert_loc` symbol span.

[Six alternating pairs on each Qt Creator input](results/mac-qt.json)
used [the exprstack runner](../exprstack/compare.py), so its `stack` key
denotes the direct conversion here. Every command matched the reference
assembly, dependencies and diagnostics. Median elapsed trial/control
ratios were 1.02373 for state, 1.00110 for image and 1.01674 for instance.
The pooled median was 1.01141, with seven wins in 18 pairs. Mac timing
noise prevents attributing this small difference to the extra instructions.
No native x86-64 result or broader correctness claim follows from this screen.

Run `python3 -B next/experiments/exprstack/verify.py next/experiments/intconv/results/mac-qt.json --rounds 6 --qt-only` from the repository root to verify the diagnostic checks, input coverage and timing pairs.

## По-русски

Для целочисленной константы проверили вызов преобразования напрямую после
уже выполненных проверок. Один переход через общий диспетчер исчез, размер
функции на ARM64 вырос на две инструкции. На трёх входах Qt Creator вышло
семь побед из 18 пар. Медиана времени опыта к контролю составила 1,01141.
Этого недостаточно для включения изменения в компилятор или переноса на
нативный стенд. Эксперимент независим от разбора шаблонов.

Команда проверки в английском разделе пересчитывает медианы и проверяет диагностику, порядок пар и состав входов.
