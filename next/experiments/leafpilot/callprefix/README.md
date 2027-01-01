# Check existing register clobbers before rebuilding them

**On x86-64 Debian the candidate saved about 0.23 seconds from 18.75 seconds on one large Qt Creator file.** Both orders improved by about 1.2% in one switched compiler. The full project and separate compiler binaries still need independent timing. [По-русски](#по-русски)

The [generator](generate.py) changes only `gcc/df-scan.cc` in a private build. GCC tracks where a call may change a register. During a local rescan, the original references already exist. The [matcher](prefix.inc) derives the candidate set from the current callee ABI and the definitions recorded so far. It skips the stack pointer and checks each reference against the original register, instruction, flags, type and list order. It keeps the original ordinal for the interleaved stack-pointer use.

The old instruction retains ownership of every reference. No borrowed element enters a sortable or releasable vector. For a nontrivial definition tail GCC can take different sorting and deduplication paths at vector length two. The candidate restores the prefix before that sort. If verification of the remaining definitions, uses, equality uses or multiword records fails, it creates the missing ordinary records before the replacement is installed.

Full verification, checking or statistics builds, explicit checking, dumps, stale instruction data, sibling or fake calls, global registers, conditional definitions and unsupported register shapes use the ordinary path. A separate [audit](audit.inc) repeats collection from the original ordinal and compares the full record sequences and the verification decision.

## Native x86-64 result

The [two pairs](measurements/x86/large.json) used the preprocessed Lua settings file from Qt Creator 16.0.1 and `-std=c++20 -O0 -g0 -fPIC`. Each run started a fresh compiler process. The switch selected either the ordinary collector or the shortcut in the same executable. Timings include assembly generation. Preprocessing, assembling and linking were excluded.

| Order | Ordinary collector | Prefix check | Trial / control |
| --- | ---: | ---: | ---: |
| A then B | 18.7595 s | 18.5305 s | 0.98779 |
| B then A | 18.7309 s | 18.5087 s | 0.98814 |

Median elapsed time fell 1.203% and CPU time fell 1.205%. The assembly hashes matched, diagnostics were empty and the [12 targeted checks](measurements/x86/check.json) matched in both states. The Linux sample did not include the separate audit. The Mac checks below use a different host and include an audit image.

## Reproduce

Use the prepared GCC 16.2 [pilot workspace](../), a fresh output location and the same preprocessed Qt Creator settings input as [iramove](../iramove/). All images include the same [lean frontend](../../foldreuse/). No PCH or build cache is used.

```sh
D=next/experiments/leafpilot/callprefix
for mode in paired audit base trial
do
  JOBS=2 bash "$D/build" "$work" "$out/call-$mode" "$mode" || exit 1
done
python3 -B "$D/large.py" "$out/call-paired/cc1plus" "$input/settings.ii.xz" \
  "$out/large.json" --audit "$out/call-audit/cc1plus"
python3 -B "$D/check.py" "$out/call-paired/cc1plus" "$out/check.json" \
  --base "$out/call-base/cc1plus" --trial "$out/call-trial/cc1plus" \
  --audit "$out/call-audit/cc1plus"
PILOT2_GCC_SOURCE="$work/src-igcc" PILOT_SANITIZE=1 python3 -B "$D/test_callprefix.py"
```

The timed pairs run in opposite orders and hash assembly and diagnostics. Use the base image as the first argument and append `--trial "$out/call-trial/cc1plus"` for separate binaries. The audit runs outside the clock. An optional `--heap-kib` is an explicit, identical GCC heap threshold for every run.

The [large Mac cross-compiler test](measurements/large.json) targeting x86 Linux matched outputs across four timed compilations and an audit. Of 219,407 verification calls, 218,084 matched a candidate prefix and 1,121 had other changes. The audit counted 17,618,713 omitted records, of which 361,281 were restored. The candidate took 2.81% more elapsed time and 2.12% more CPU time in this two-pair sample.

[Twelve smaller cases](measurements/check.json) matched across both switched states, both separate images and the audit. They include 32-bit and 64-bit targets, MS and System V calling conventions, target options, inline assembly, sibling calls, exceptions and explicit checking. A separate [small model](model.cc) exercises the actual helper with 129 simulated registers, 20,000 randomized masks, invalid old records, varying tails and ordinal wrap under AddressSanitizer and UndefinedBehaviorSanitizer.

## По-русски

На Debian x86-64 компиляция большого файла Qt Creator заняла 18,7595 с с обычной перепроверкой и 18,5305 с с быстрым путём. В обратном порядке получили 18,7309 и 18,5087 с соответственно. Медианное сокращение времени составило 1,203%, затрат процессора 1,205%. Ассемблер совпал во всех четырёх запусках, диагностика пустая. Ещё 12 примеров совпали в обоих режимах.

В этих двух парах использовался один компилятор с переключателем и уже обработанный препроцессором файл. Проверка включает генерацию ассемблера. Она не измеряет сборку всего проекта или эффект отдельной компоновки бинарника.

GCC учитывает регистры, которые может изменить вызов функции. При повторной проверке кандидату часто достаточно сверить готовый список. Если форма вызова сложнее ожидаемой или меняются другие записи, он возвращается к обычной обработке и восстанавливает пропущенные элементы.

На большом файле Qt Creator проверка подтвердила 216 963 неизменившихся вызова. На Mac с целевой платформой x86 Linux оба порядка замера показали замедление. В среднем по двум парам время выросло на 2,81%, затраты процессора на 2,12%. Ассемблер и диагностика совпали. На 12 дополнительных примерах совпали все пять вариантов. Команды выше позволяют повторить измерения на Debian и отдельно проверить модель под санитайзерами.
