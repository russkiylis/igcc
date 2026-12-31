# Fewer copies of the C++ token buffer

**Keep the default growth rule on x86-64 Linux.** On three Qt Creator inputs, this trial cut the volume of token-buffer copies but lost all 48 native timing pairs. The median per-process peak saving on Linux was below 0.3 MiB in both runs. The experiment stays outside the default package. [По-русски](#по-русски)

## What changes

GCC 16.2 collects preprocessed C++ tokens in a single garbage-collected vector before parsing the translation unit. When that vector runs out of room, [the allocator](https://github.com/gcc-mirror/gcc/blob/releases/gcc-16.2.0/gcc/ggc-common.cc) can allocate a larger block and copy the old one.

The trial changes only the append in [cp_lexer_new_main](https://github.com/gcc-mirror/gcc/blob/releases/gcc-16.2.0/gcc/cp/parser.cc). The initial allocation stays the same. When the buffer fills between 16,384 and 524,287 tokens, the trial asks for two additional slots per existing token. On the tested build, the GC allocator rounds that request up to the next power of two in bytes. This skips an intermediate reallocation. Smaller and larger buffers keep the existing growth rule. The lexer still constructs the same token and uses the same GCC storage and garbage collection.

An instrumented local run counted 886,291–944,913 tokens per Qt input, with 24 bytes per token. Both versions finished with a 32 MiB buffer. The control grew seven times and copied about 31.75 MiB of old blocks. The trial grew four times and copied about 10.75 MiB. These copy totals describe each of those inputs. They do not measure peak memory.

**Trade-off.** A file ending immediately after a skipped allocation may reserve more address space than before, even if much of it remains untouched. Larger reservations can also affect when GCC collects garbage. Per-process peaks do not predict simultaneous peak usage across a parallel build.

## Native x86-64 Debian results

Each direction covered eight pairs on each of three Qt Creator files. Each fresh `cc1plus` produced assembly at `-O2`, without PCH, a wrapper or a result cache. Ratios divide trial time by control time, so values above one mean a slower compiler.

| Order | Elapsed ratio | CPU ratio | First-pair elapsed ratio | Lower peak RSS | Median paired RSS saving | Fewer minor faults |
|---|---:|---:|---:|---:|---:|---:|
| Forward | 1.0037 | 1.0038 | 1.0051 | 20/24 | 0.293 MiB | 280 |
| Reverse | 1.0037 | 1.0037 | 1.0040 | 20/24 | 0.231 MiB | 267 |

All 24 compatibility checks around buffer sizes matched. The six PCH checks and the separate four-round allocation threshold verification also passed. Lower fault counts alone do not establish a time saving. A separate allocator-level experiment could investigate whether remapping existing physical pages is cheaper than copying them. It would also need to account for page-table updates, pointer relocation and garbage collection. The measured result gives no reason to ship this change.

**Twelve simultaneous jobs** gave no clear speedup. Two runs of six pairs reversed the starting order. Each batch compiled four copies of each of the three files, with separate outputs.

| Median across batches | Control | Trial |
|---|---:|---:|
| Elapsed time | 2.3488 s | 2.3473 s |
| Total child CPU time | 24.7798 s | 24.7014 s |
| Peak sampled sum of anonymous RSS | 2807.06 MiB | 2802.50 MiB |

Pairing each batch with its control gave a median elapsed ratio of 1.000911, with a sample standard deviation of 0.01575 and 6 wins in 12 pairs. The median paired CPU ratio was 0.997271. The trial saved a median 5.80 MiB of anonymous memory across the twelve jobs, with a lower peak in 7 pairs. Each batch had at least 207 samples. Paired differences and ratios can differ from calculations on the two independent medians in the table.

## Local cross-compiler results

These macOS binaries target x86-64 Linux. Each observation launched a fresh `cc1plus` and compiled a Qt Creator source file to assembly at `-O2`. The harness compared dependencies, diagnostics and assembly. It used no PCH, build cache or warm-up compilation. It read image hashes before timing, so filesystem caches may be warm.

| Order | Pairs | Lower peak RSS | Median paired saving | Median saving in the first pair per input | Elapsed time change |
|---|---:|---:|---:|---:|---:|
| Forward | 12 | 12 | 16.42 MiB | 16.38 MiB | +1.05% |
| Reverse | 12 | 12 | 16.38 MiB | 16.42 MiB | +2.70% |

The first-pair column uses three pairs per row. The two runs reverse both input order and which compiler goes first. The separate boundary checks matched on 24 cases covering pragmas, byte lists and malformed input near the tested vector sizes.

The x86-64 Linux build may release physical pages earlier. [The existing memory patch](../../patches/memory.patch) lets `ggc_free` use `MADV_DONTNEED` on eligible large private mappings. That path is disabled on the Mac host. A lower copy count can still reduce page faults on Linux even if peak memory changes little.

## Reproduce on x86-64 Debian

Use the [native ThinLTO build](../../BUILD.md) and matching GCC 16.2 toolchain, with `work` pointing at the tree containing `native` and `src-igcc`. Set `qmlcomm` and `private` as for [exprstack](../exprstack/). A control from [parmtail](../parmtail/) can be reused if the tree, flags and build inputs are identical. Both generators write the same control source.

~~~sh
set -eu
d=next/experiments/tokenbuffer
out=$(mktemp -d "$work/tokenbuffer.XXXXXXXX")
bash "$d/build" "$work" "$out/base" base
bash "$d/build" "$work" "$out/step" step
a=$out/base/cc1plus
b=$out/step/cc1plus
python3 -B "$d/measure.py" "$a" "$b" "$out/main" \
  --source "$qmlcomm" --private "$private" --rounds 8
python3 -B "$d/measure.py" "$a" "$b" "$out/reverse" \
  --source "$qmlcomm" --private "$private" --rounds 8 --reverse
python3 -B "$d/verify.py" "$out/main/report.json" "$out/reverse/report.json" --rounds 8
python3 -B "$d/check.py" "$a" "$b"
python3 -B "$d/test_tokenbuffer.py"
~~~

The local reports keep nanoseconds of elapsed and CPU time, peak resident KiB and minor page faults per invocation. The independent verifier checks compiler identities, pair ordering, input and output digests across repeats and recomputes the aggregates. Positive `saved_mib` means a lower peak. Timing ratios below one mean a faster trial.

## Check smaller inputs and GC checking

The edge suite targets both sides of six allocation thresholds, plus four C++ files with aliases of a class template. The token counts include EOF. They refer to a build with 24-byte tokens and an 8-byte vector prefix. Each file is compiled independently. The verifier recomputes the input hashes and checks the complete sample sequence.

~~~sh
python3 -B "$d/edges.py" "$a" "$b" "$out/edges" --rounds 4
python3 -B "$d/verify_edges.py" "$out/edges/report.json" --rounds 4
python3 -B "$d/edges.py" "$a" "$b" "$out/checking" --rounds 2 --checking
python3 -B "$d/verify_edges.py" "$out/checking/report.json" --rounds 2
python3 -B "$d/test_edges.py"
python3 -B "$d/check_pch.py" "$a" "$b"
~~~

Here are the median paired MiB saved on the Mac host. **Negative entries mean higher peak memory.** Each column used four pairs per file except the runtime checking column, which used two. The last two columns refer to separate diagnostic builds.

| Input | Tokens | Normal | Runtime `-fchecking=2` | GC checking | Later growth |
|---|---:|---:|---:|---:|---:|
| Template aliases | 50,000 | 1.13 | 1.16 | 1.01 | 0.05 |
| Template aliases | 100,000 | 1.09 | 1.13 | −2.96 | 0.11 |
| Template aliases | 150,000 | 1.09 | 1.10 | −3.01 | 0.03 |
| Template aliases | 200,000 | 5.09 | 5.14 | 5.04 | −0.07 |
| Empty declarations | 349,526 | 4.92 | 4.96 | −11.00 | −0.01 |
| Empty declarations | 699,050 | 4.98 | 4.95 | −11.00 | 0.03 |
| Empty declarations | 699,051 | 20.98 | 21.00 | 21.00 | 16.01 |

For the GC checking comparison we privately recompiled the units using `ENABLE_GC_CHECKING` in the running compiler (`ggc-page.cc`, `ggc-common.cc` and `cp/pt.cc`) for **both** images. The rest of the native build was reused. This was a targeted test of GC poisoning, separate from a full GCC checking bootstrap. The macro makes GCC write to the entire allocation, including unused space. The runtime `-fchecking=2` flag does not enable that code. At 100,000 tokens the trial already reserves an 8 MiB block where the control uses 4 MiB. At 349,526 tokens the trial reserves 32 MiB where the control uses 16 MiB. The previous blocks also affect peak RSS.

The local later-growth variant skipped only the 16 MiB block by applying the larger request at a full buffer between 262,144 and 524,287 slots. It kept the normal allocation rule under checking and while writing PCH. It reduced the impact on medium inputs, but still over-reserved for some larger workloads. This diagnostic variant is not part of the build script.

### Precompiled headers

The Mac checks generated and then consumed each compiler's **own** PCH. The test required an actual PCH load in the `-H` trace and treated invalid PCH warnings as errors. It compared assembly with a plain include and checked dependency output and diagnostics across the two compilers. Three header sizes, two runtime checking levels and two allocator configurations gave twelve matched comparisons. The PCH files varied by up to 178 bytes in this sample. Cross-image PCH reuse and byte-identical PCH files were outside the test. The parser drops its main parser root before final cleanup writes a PCH. Avoid assuming that all spare lexer capacity is serialized.

## Simultaneous compilation on Linux

Run each compiler on twelve independent jobs. Each of the three inputs appears four times, with a separate output path for every invocation. This isolates simultaneous compiler memory use under a repeated workload. It does not include a build scheduler, file graph, assembler or linker.

~~~sh
python3 -B "$d/parallel.py" "$a" "$b" "$out/jobs" \
  --source "$qmlcomm" --private "$private" --jobs 12 --rounds 6
python3 -B "$d/parallel.py" "$a" "$b" "$out/jobs-reverse" \
  --source "$qmlcomm" --private "$private" --jobs 12 --rounds 6 --reverse
python3 -B "$d/verify_parallel.py" "$out/jobs/report.json" "$out/jobs-reverse/report.json" \
  --jobs 12 --rounds 6
python3 -B "$d/test_parallel.py"
~~~

Each batch starts a wall clock before launching the first compiler. Linux process descriptors signal exits, so the clock can stop after the last child exits without waiting for the next memory sample. The monitor adds up `RssAnon` from its own active children's `/proc/<pid>/status` approximately every 10 ms. It reports the highest sampled sum. The sum excludes file-backed pages like compiler code and can miss short spikes. Compare this measure only against another batch with the same job count and inputs. The verifier gives the median wall time, sample standard deviation in seconds, and median of paired ratios. The standard deviation describes variation between runs.

## Can a 64-bit host reserve a large contiguous range?

The existing GCC allocator offers a useful first experiment. [va_gc::reserve](https://github.com/gcc-mirror/gcc/blob/releases/gcc-16.2.0/gcc/vec.h) computes a size class, requests a GC object and records the actual capacity. On the Linux mmap path [alloc_page](https://github.com/gcc-mirror/gcc/blob/releases/gcc-16.2.0/gcc/ggc-page.cc) already obtains large new blocks through private anonymous mappings. A bounded reservation through this vector API could skip intermediate copies without changing ownership or addresses during appends within that capacity. Fresh pages may remain untouched until needed. Recycled pages and checking builds can behave differently. GCC immediately charges the full object size to its allocation counter. A large upfront reservation can advance collection or fail under a process memory limit.

A raw mapping attached to `cp_lexer::buffer` would violate GCC's assumptions. The generated collector marks the vector as a GC object and follows its token trees. The PCH path calls `gt_pch_note_object`, which can ask for the full GC allocation size. A buffer allocated outside GCC would need explicit integration for marking, size lookup, freeing, image serialization and relocation. Changing the size of an existing mapping in place would also require changes to page lists, size classes, accounting and recycling.

A future trial could reserve a bounded chunk only after a real translation unit crosses a size threshold. It should compare small files, very large files and constrained builds, keep the normal path for checking and PCH generation, and measure collection frequency as well as RSS. The present trial stays inside the existing GC vector API.

## По-русски

Пока GCC читает файл, он несколько раз увеличивает буфер токенов. Каждый раз приходится копировать уже прочитанные данные. В эксперименте для буферов среднего размера GCC пропускает часть промежуточных выделений. На трёх исходниках Qt Creator объём копирования в каждом процессе сократился примерно с 31,75 до 10,75 МиБ.

На Mac пик памяти снизился примерно на 16 МиБ во всех 24 парах. На Debian x86-64 экономия оказалась меньше 0,3 МиБ, а время выросло на 0,37% в обоих прогонах. Все 48 пар по времени выиграла исходная версия. Отдельная сборка с проверками памяти GCC выявила ещё один риск. На средних входах пик вырос примерно на 3 МиБ, а на границе в 349 526 токенов — на 11 МиБ. В обычном компиляторе сохраняем исходное правило роста.

При одновременном запуске 12 компиляций трёх файлов на Debian выигрыш по времени разделился поровну, по шесть побед. В парном сравнении медиана времени выросла на 0,09% при стандартном отклонении отношений 1,58%. Пик суммарной анонимной памяти снизился в семи парах из двенадцати. Медианная экономия составила 5,8 МиБ на все процессы вместе при общем расходе около 2,74 ГиБ. Проверки шести сценариев с PCH и четырёх повторов на границах роста буфера прошли.
