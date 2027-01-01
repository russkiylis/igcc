# Three GCC changes for C++ code generation on x86

**About 1.29 seconds saved across two large Qt Creator files, from 27.66 to 26.37 seconds.** All four paired comparisons improved. The two files were already preprocessed. Each comparison used the same executable with the changes switched off or on. [По-русски](#по-русски)

| Qt Creator 16.0.1 file | Control | Three changes | Elapsed time saved | CPU time saved |
| --- | ---: | ---: | ---: | ---: |
| Lua bindings, `settings.cpp` | 17.049 s | 16.251 s | 4.68% | 4.68% |
| Lua bindings, `gui.cpp` | 10.613 s | 10.121 s | 4.63% | 4.63% |
| Sum for the two files | 27.662 s | 26.373 s | 4.66% | 4.66% |

[Clean build measurements](results/) include 14 Lua binding files, a linked 47-object Qt target, and direct comparisons with the exp2 and pilot3 releases. The three changes are experimental.

## What changed

Both states use the pilot3 source changes to [fold C++ expressions](../../foldreuse/) and [defer garbage collection when enough memory is available](../../heap/defer/). They use the same compiler profile and link settings. The control is state 0 of this experiment, built before BOLT. The packaged pilot3 has its own post-link profile.

| Step | Work saved | What the audit checks |
| --- | --- | --- |
| [IRA move selection](../iramove/) | Find legal zero-penalty alternatives for common x86 integer moves from masks derived from the machine descriptions. | Run the ordinary alternative search and compare masks. |
| [Call rescans](../callprefix/) | Compare the registers a call may modify with existing references before allocating replacements. | Recreate the original references and check their order and the decision to replace them. |
| [IRA move costs](../costrow/) | Group alternatives with the same cost rules and evaluate smaller tables for 32-bit and 64-bit moves. | Recompute the costs consumed by the allocator, including memory eligibility. |

State **1** enables the first two changes. State **2** enables all three. Unrecognized patterns continue through GCC's ordinary code. The [generator](generate.py) validates the input sources and replaces five backend objects in a private build. The folding change lives in one C++ frontend object.

## What was measured

The [raw timings](measurements/large.json) cover C++ compilation through assembly generation on x86-64 Debian with `-std=c++20 -O0 -g0 -fPIC`. A fresh compiler process ran for every sample. There was no PCH, object cache or reused compiler process. Each file ran twice per state with opposite orders. Both assembly hashes agreed within each file and diagnostics were empty. Preprocessing, the assembler and linking are excluded.

| Order | Settings control → trial | GUI control → trial | Sum control → trial |
| --- | ---: | ---: | ---: |
| Control first | 17.0479 → 16.2196 s | 10.6233 → 10.1341 s | 27.6712 → 26.3537 s |
| Trial first | 17.0507 → 16.2828 s | 10.6019 → 10.1087 s | 27.6526 → 26.3915 s |

The first table uses medians. For the sum, add both files' elapsed nanoseconds within each order before calculating the trial/control ratio. The saving is one minus the median of those ratios. The sum estimates two serial compilations. These four pairs do not establish an end-to-end project speedup or the effect of independent linking.

The [29 native cases](measurements/check.json) used all three states of the same executable. They cover 32-bit, 64-bit and x32 targets, calling conventions, TLS, global registers, SIMD options, different optimization levels, checking and the IRA dump. GCC rejects the MS calling convention on x32, so that case exercises the native calling convention. A [separate cross-compiler audit](measurements/audit.json) checked the same inputs with all three states and an independent verification build. It checked 5,596 move selections, 2,201 call prefixes and 2,776 move cost evaluations. Output comparisons are local to each toolchain.

## Reproduce

To verify the archived numbers and check cases, run the first command below. With the prepared [GCC 16.2 pilot workspace](../), the next two commands regenerate 35 backend sources across seven modes, verify the shared frontend, test the selector and check archive order. [Source hashes](source-sha256.json) omit only the first source-location directive, whose path depends on the build directory. The verifier checks that directive separately.

```sh
D=next/experiments/leafpilot/stackx
python3 -B "$D/report.py"
python3 -B "$D/report.py" --source "$work/src-igcc"
PILOT2_GCC_SOURCE="$work/src-igcc" python3 -B "$D/test_stackx.py"
```

For a native run, use the same private Debian environment as the [Qt Creator Lua workload](../../heap/defer/), the installed igcc 0.5.0 exp2 toolchain and a verified Qt Creator 16.0.1 source archive. Choose a fresh output parent. The [input builder](make_inputs.py) runs the recorded commands with `-E`, normalizes the temporary source root and verifies each decompressed SHA256 before storing the two compressed inputs locally.

```sh
python3 -B "$D/make_inputs.py" "$archive" "$out/inputs"
JOBS=2 bash "$D/build" "$work" "$out/paired" paired
python3 -B "$D/large.py" "$out/paired/cc1plus" "$out/inputs/settings.ii.xz" \
  "$out/large.json" --states 02 --other "$out/inputs/gui.ii.xz"
python3 -B "$D/check.py" "$out/paired/cc1plus" "$out/check.json"
```

Use a new report for every comparison. Pass `--states 01` to measure just the first two changes, or `--states 12` for the additional effect of the cost tables. The `pairduo` build contains states 0 and 1 with ordinary cost source. A separate `audit` build can be passed to either Python command via `--audit "$out/audit/cc1plus"`. Use `auditduo` for a two-change comparison. Verification runs are outside the measured interval.

### Separate compilers

The independent modes `base`, `duo` and `trio` correspond to 0, 1 and 2. The [kit verifier](kit.py) rejects switched and instrumented binaries. It checks the source recipe, manifest, original frontend, memory policy, profile and selected compiler. This example tests separate binaries, then compiles all 14 Lua units with their headers and the assembler.

```sh
for mode in base trio
do
  JOBS=2 bash "$D/build" "$work" "$out/$mode" "$mode" || exit 1
done
python3 -B "$D/kit.py" "$work" "$out/base" "$out/trio" "$out/smoke"
python3 -B "$D/compare.py" "$work" "$archive" "$out/base" "$out/trio" "$out/full.json" \
  --jobs 4 --rounds 2 --gc settings --capacity
```

For [BOLT](postlink.py), train each compiler on the same JsonCpp 1.9.6 and standard-library inputs or replay a previous verified pair. Use `--tuned "$out/kit" --matched` with `compare.py` to measure both optimized images. Omitting `--matched` when selecting the BOLT kit compares the installed exp2 toolchain against the optimized candidate.

```sh
python3 -B "$D/postlink.py" build "$work" "$out/base" "$out/trio" "$profile" "$out/kit" \
  --train "$jsoncpp"
python3 -B "$D/postlink.py" check "$work" "$out/base" "$out/trio" "$out/kit" "$out/post-smoke"
```

## По-русски

[Замеры чистой сборки](results/#по-русски) охватывают 14 файлов привязок Lua и 47 объектов Qt с линковкой. Есть прямые сравнения с выпущенными пакетами exp2 и pilot3. Три правки остаются экспериментальными.

**На двух больших файлах Qt Creator удалось сэкономить около 1,29 секунды из 27,66.** Для `settings.cpp` время сократилось с 17,049 до 16,251 с, для `gui.cpp` с 10,613 до 10,121 с. Выигрыш по сумме составил 4,66%. Он сохранился в обоих порядках запуска на каждом файле.

В обеих версиях действуют изменения pilot3 для свёртки выражений C++ и сборки мусора. Проверяемые правки касаются дальнейшей генерации кода. Компилятор быстрее выбирает варианты пересылки данных между регистрами и памятью, сверяет уже известные сведения о вызове функции и использует более короткие таблицы для расчёта стоимости пересылок.

Замеры сделаны на x86-64 с `-O0 -g0`. Каждый запуск начинался с нового процесса и файла, уже прошедшего препроцессор. Время измерено до получения ассемблерного текста. На каждом файле выполнены две пары запусков одним бинарником с переключателем. Ассемблер совпал, диагностика пустая. Ещё 29 примеров прошли во всех трёх режимах. По этим измерениям пока нельзя оценить сборку целого проекта с обработкой заголовков, ассемблированием и линковкой.

Для проверки чисел достаточно `python3 -B next/experiments/leafpilot/stackx/report.py`. Команды выше воспроизводят исходные файлы и собирают варианты в отдельных каталогах. Нулевой режим оставляет поведение pilot3 до BOLT, первый включает две правки, второй добавляет третью. Варианты `base`, `duo` и `trio` собираются отдельными исполняемыми файлами без экспериментального переключателя.
