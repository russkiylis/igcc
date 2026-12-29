# Where the other 19 seconds go

**The same prefix reuse saves roughly 1.2 seconds in each of two very different files.** In one it removes most of the cost. In the other it leaves over 30,000 functions to compile.

Qt Creator 16.0.1 Lua plugin, `-O0 -g0`, one x86-64 compilation at a time. These are profiles of unchanged sources in separate runs. See [the edit experiment](../../search/) for complete series including preparation time. We did not link these files.

| Observation | `messagemanager.cpp` | `settings.cpp` |
|---|---:|---:|
| Direct compilation, exp2 | 1.708 s | 19.803 s |
| Separate `-S` invocation, exp2 | 1.699 s | 18.025 s |
| Assembling that output, exp2 | 0.015 s | 1.812 s |
| Instrumented candidate, normal → resumed | 1.820 → 0.590 s | 18.791 → 17.624 s |
| Preparation of the saved state | 1.358 s | 1.682 s |
| Functions in either run | 297 | 30,706 |
| GC callbacks inside the two intervals | 0 → 0 | 1.641 → 1.728 s |
| Number of collections per run | 0 | 3 |

The callback intervals use the same [corrected preprocessor](../../search/) in the ordinary and resumed runs. They exclude assembling the result. Each is one observation. Repeating setup for each edit would consume the saving. In the resumed `settings.cpp` interval the time from the register allocator's pass start to the next pass is 2.010 s. The corresponding reload interval is 1.666 s. Intervals include housekeeping and gaps before the next callback. Sampling independently found 200 hits in `process_bb_for_costs` among 4,895 samples from the start of IPA in the two resumed runs.

The separate GCC time report shows 1.78 s parsing, 5.40 s deferred language work and 11.62 s optimization and generation for `settings.cpp`. Its 4.74 s for template instantiation and 1.63 s for garbage collection **overlap** those phases. Summing them again would inflate the total. These are estimates of cost, not an achievable speedup.

## Reproduce

```sh
cd next/experiments/pass_cost
python3 -B verify_large.py
python3 -B verify_large.py --creator "$CREATOR"
python3 -B large.py "$CREATOR" "$WORK/resolved/cxx" new-profile.json.gz
```

The last command requires the private lab2 environment from the [header experiment](../../search/) and plugin headers. Both profiled builds, the separate assembly and the time report have to agree with the ordinary compiler on object bytes and dependencies. The checks also cover return codes, diagnostic bytes after stripping measurements, function counts and pass frequencies. The report keeps aggregate symbol samples without raw addresses.

## По-русски

После загрузки уже разобранных заголовков обе компиляции стали короче примерно на 1,2 секунды. Для `messagemanager.cpp` это основная часть работы. Для `settings.cpp` остались 30 706 функций и почти две секунды на превращение ассемблерного текста в объектный файл. Само сохранение состояния тоже стоит времени. Для разовой правки его подготовка может обойтись дороже экономии.

Три прохода сборщика мусора заняли 1,64 секунды в обычном процессе и 1,73 секунды при повторном использовании разбора. Это время уже входит в замер компилятора. Внутри GCC много работы у распределителя регистров. В приведённом замере на один из его проходов ушло около двух секунд. Проверку скорости после разных правок смотри [отдельно](../../search/#по-русски).
