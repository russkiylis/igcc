# Compute x86 move costs from smaller tables

**On x86-64 Debian, GCC saved 0.25–0.29 seconds from about 18.8 seconds on a large Qt Creator file.** The median time saving was 1.43% in two pairs using one switched compiler. A separate Mac run was slower. [По-русски](#по-русски)

## Native x86-64 measurements

The [two pairs](measurements/x86/large.json) compile Qt Creator 16.0.1's preprocessed Lua settings file. Each run starts a fresh process with `-std=c++20 -O0 -g0 -fPIC`. Both sides include the [folding frontend](../../foldreuse/). The clock covers C++ compilation through assembly generation. Preprocessing, assembling and linking are outside this measurement. There is no PCH or object cache.

| Order | Ordinary IRA | Reduced tables | Trial / control |
| --- | ---: | ---: | ---: |
| A then B | 18.8198 s | 18.5317 s | 0.98469 |
| B then A | 18.8081 s | 18.5586 s | 0.98674 |

Elapsed time fell 1.429% and CPU time fell 1.428%. Assembly matched across the four runs, and diagnostics were empty. All [17 targeted cases](measurements/x86/check.json) matched in both states, including a byte comparison of the IRA dump. These timings cover a single translation unit. Independently linked compilers and larger projects need separate measurements.

## What changes

During register allocation GCC compares ways of moving a value. The [generator](generate.py) reads the actual x86 integer move constraints from pinned GCC 16.2 sources. It groups equivalent alternatives and removes impossible ones for plain register and memory operands. The 28 alternatives for a 64-bit move become nine groups. The 18 alternatives for a 32-bit move become eight.

The [lookup](costs.inc) still considers GCC's preferred alternatives, target register availability, memory costs, the direction of a move, the block frequency and the special TLS memory restriction. The memory flag for the first operand can affect spilling even if the second operand fails. The table keeps those cases. A store from a hard register produces no pseudo-register cost, so it skips evaluation only if the required move table is already initialized.

The ordinary loop handles unrecognized instructions, other modes, constants, subregisters, inline assembly, an existing class preference, plugin use, dumps, statistics and checking. These tables apply to the cost calculation in `ira-costs.cc`. The [separate IRA experiment](../iramove/) answers a different question in `ira.cc`, finding alternatives with no reload or penalty. In particular, the two loops interpret the `*` constraint modifier differently.

## Reproduce

Use a prepared [pilot workspace](../) and the [same pinned input](../iramove/) with a fresh output parent. For the native measurements, only the paired compiler and the first two Python commands are needed.

```sh
D=next/experiments/leafpilot/costrow
JOBS=2 bash "$D/build" "$work" "$out/row-paired" paired
python3 -B "$D/large.py" "$out/row-paired/cc1plus" "$input/settings.ii.xz" "$out/large.json"
python3 -B "$D/check.py" "$out/row-paired/cc1plus" "$out/check.json"
for mode in audit base trial
do
  JOBS=2 bash "$D/build" "$work" "$out/row-$mode" "$mode" || exit 1
done
python3 -B "$D/check.py" "$out/row-paired/cc1plus" "$out/verified.json" \
  --audit "$out/row-audit/cc1plus" --base "$out/row-base/cc1plus" --trial "$out/row-trial/cc1plus"
python3 -B "$D/large.py" "$out/row-base/cc1plus" "$input/settings.ii.xz" "$out/separate.json" \
  --trial "$out/row-trial/cc1plus" --audit "$out/row-audit/cc1plus"
PILOT2_GCC_SOURCE="$work/src-igcc" PILOT_SANITIZE=1 python3 -B "$D/test_costrow.py"
```

## Independent checks

The audit runs the ordinary loop after computing the candidate result. It compares every consumed pseudo-register cost, memory cost and memory eligibility flag. In the [Mac cross-compiler run](measurements/large.json), the candidate handled 258,243 of 533,175 calls. The input produced identical assembly and the same cross-compiler diagnostics in four timed runs and the additional audit. Elapsed time increased 14.97%, and CPU time increased 11.19% on this busy host. The host and toolchain differ from Debian, so the samples are kept separate.

[Seventeen cases on Mac](measurements/check.json) matched across five states. They cover 32-bit, 64-bit and x32 targets, TLS, caller and callee options, AVX, APX, explicit checking, optimization levels and dumps. An [independent C++ model](model.cc) checks the generated helper against unmerged alternatives for 30,000 randomized cost matrices under AddressSanitizer and UndefinedBehaviorSanitizer.

## По-русски

При распределении регистров GCC оценивает стоимость разных способов переслать значение. Для двух частых команд x86 мы заранее собрали варианты с одинаковой ценой в группы. Вместо 28 вариантов для 64-битного значения осталось девять групп, вместо 18 для 32-битного осталось восемь. Стоимость регистров и памяти по-прежнему определяется для текущей функции и её параметров.

На Debian x86-64 в первой паре время сократилось с 18,8198 до 18,5317 с, в обратном порядке с 18,8081 до 18,5586 с. Медианная экономия составила 1,43%. Ассемблер совпал, диагностика пустая. Дополнительно совпали 17 случаев, включая дамп распределителя регистров. Это один файл после препроцессора и один компилятор с переключателем. Выигрыш на целом проекте ещё нужно измерить.

На Mac с целевой платформой x86 Linux при высокой нагрузке замер показал замедление на 14,97%. Все сравнения результатов прошли. При дополнительной проверке обычный алгоритм перепроверил 258 243 срабатывания короткого пути. Отдельно проверили 30 000 случайных наборов стоимостей под санитайзерами.
