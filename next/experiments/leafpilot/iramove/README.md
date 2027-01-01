# Exact IRA alternatives for x86 integer moves

**A native x86-64 test cut about 0.24 seconds from 18.75 seconds on a large Qt Creator translation unit.** This is a two-pair result in one switched compiler. The effect on a separately linked build and a complete project is still open. [По-русски](#по-русски)

The [generator](generate.py) reads three pinned machine descriptions for GCC 16.2 and derives masks for register-to-register, register-to-memory and memory-to-register transfers. It preserves instruction extraction, preprocessing, preference lookup and the original assertion. Each query verifies the actual constraint strings, checks target-dependent register classes under the current function's options, and intersects with GCC's preferred alternatives. The original code runs on an empty intersection, inline asm, subregisters, constants, checking builds, explicit checking and unknown descriptions.

A question mark introduces a positive penalty. Reloads also have a positive cost. Once an exact alternative exists, GCC returns only zero-penalty matches. For these three descriptions there are no digit ties or commutative operands. The register or memory shape alone determines whether an immediate-only constraint can match. The audit runs the original loop even on shortcut hits and checks its exact mask.

## Native x86-64 result

The [two pairs](measurements/x86/large.json) compiled the already preprocessed Qt Creator Lua settings input with `-O0 -g0 -std=c++20 -fPIC`. They include assembly generation. They exclude preprocessing, assembling and linking.

| Order | Ordinary IRA | Move shortcuts | Trial / control |
| --- | ---: | ---: | ---: |
| A then B | 18.7495 s | 18.5032 s | 0.98686 |
| B then A | 18.7508 s | 18.5121 s | 0.98727 |

Median elapsed time fell 1.29%, and CPU time also fell 1.29%. The four assembly hashes matched, diagnostics were empty, and all [eleven targeted cases](measurements/x86/check.json) matched in both states. The separate verification run below used a Mac cross-compiler, so its absolute times and assembly hashes should be read independently.

## Reproduce

Use the prepared 16.2 workspace from [the pilot](../). The build uses the same lean [folding frontend](../../foldreuse/) and [private backend replacement](../slots/trial.mk) for all modes. Use fresh directories under an existing private output parent.

```sh
D=next/experiments/leafpilot/iramove
for mode in paired audit base trial
do
    JOBS=2 bash "$D/build" "$work" "$out/ira-$mode" "$mode" || exit 1
done
python3 -B "$D/large.py" "$out/ira-paired/cc1plus" "$input/settings.ii.xz" "$out/large.json" \
    --audit "$out/ira-audit/cc1plus"
python3 -B "$D/check.py" "$out/ira-paired/cc1plus" "$out/check.json" \
    --audit "$out/ira-audit/cc1plus" --base "$out/ira-base/cc1plus" --trial "$out/ira-trial/cc1plus"
```

The larger run accepts plain or compressed preprocessed input. The default digest is for the Qt Creator 16.0.1 Lua settings input. Use `--sha256` with the digest of a different uncompressed input. To compare separate binaries use the base compiler as the first argument to `large.py` and append `--trial "$out/ira-trial/cc1plus"`. Two pairs run in opposite orders, with assembly and diagnostics verified after each timing. The optional audit runs separately. No PCH or object cache is used.

[Eleven compile-only tests](measurements/check.json) on an arm64 Mac targeting x86 Linux matched in all five states, including x86-32, x86-64, no MMX or SSE, AVX2, AVX-512, per-function target options, inline asm and checking. The audit verified 964 of 1,700 calls on the fast path. For the [large unit](measurements/large.json), AB and BA candidate/control elapsed ratios were 0.833 and 1.135. The host was busy. Identical assembly and identical cross-compiler warnings establish consistency for this input. They do not establish a performance gain.

## По-русски

На x86-64 в двух парах замеров время сократилось с 18,7495 до 18,5032 с и с 18,7508 до 18,5121 с. Медианное сокращение времени составило 1,29%. Во всех четырёх запусках ассемблер совпал, предупреждений и ошибок не было. Это один уже обработанный препроцессором файл и один бинарник с переключателем. Полную сборку проекта отдельными компиляторами ещё нужно проверить.

При перепроверке на Mac в большом `settings.cpp` из Qt Creator ускоренный путь сработал 476 466 раз из 725 205 вызовов. При каждой проверке исходный IRA получил ту же маску вариантов. Для трёх команд пересылки данных на x86 генератор заранее разбирает ограничения из GCC 16.2. Код проверяет доступность регистров в текущей функции и учитывает предпочтения GCC. При сомнении выполняется обычный поиск.

На Mac проверены 11 примеров в пяти режимах, включая отдельные компиляторы, 32 и 64 бита, AVX и смену параметров внутри файла. Ассемблер и диагностика совпали. На Mac порядок запуска сильно повлиял на время, поэтому эти замеры скорости не смешиваем с Linux. Для проверки на Debian используй команды выше.
