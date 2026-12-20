# Porting to GNU GCC 16.2.0

The reference for this branch is the [released GNU compiler](https://gcc.gnu.org/releases.html). A comparison to Debian GCC 14 measures the change of compiler generation as well as any optimization. For attribution, compare the same driver, headers and runtime with original and experimental 16.2 front ends. [The screening tool](tools/screen.py) changes only the directory containing cc1 and cc1plus.

## Build and selection

1. Build an unmodified C and C++ compiler from the pinned GNU source. Install into a private staging directory.
2. Check the [original file digests](patches/before.sha256), then patch a second source tree with zero fuzz and check the [resulting digests](patches/after.sha256). Keep the original as the control. The script refuses to patch an existing tree.
3. Compile the compiler with Clang 19 instrumentation. Collect independent training profiles from libpng, jsoncpp and [a small STL workload](tools/standard.cc). The measured Qt, Eigen, fmt, zlib and Ninja files are excluded.
4. Recompile the compiler using those execution frequencies and ThinLTO. Package the matching plugin SDK and all three hosts (`cc1`, `cc1plus`, `lto1`) together. GCC compares the full configure string when a plugin uses `plugin_default_version_check`. When enabled, BOLT instruments and reorders the host executables. The program being built still goes through GNU's C or C++ front end, optimizer and code generator.
5. Package the original driver, runtime, plugin and LTO tools with the selected cc1/cc1plus. Verify the package, diagnostics, compiler identification and produced code separately. The compiler's PGO and BOLT training does not enable either feature in applications.

## Source review

| Area in GNU 16.2 | Finding and change | Limits |
|---|---|---|
| [Diagnostic file cache](patches/refill.patch) | The old input.cc logic moved to gcc/diagnostics/file-cache.cc. A long line without a delimiter was rescanned from the beginning after every refill. Resume one byte back to handle a split CRLF. Recompute the pointer after the final read, which can still move the buffer. | Keep the original rules for a trailing CR and missing final newline. |
| [PCH file ownership](patches/pch-close.patch) | In gcc/c-family/c-pch.cc, c_common_read_pch already closes the descriptor after fdopen fails or through fclose. Remove a second close in the caller. | A correctness fix. PCH is disabled in the speed tests. |
| [C++ visibility](patches/visibility.patch) | gcc/cp/decl2.cc normally walks a type graph and tracks visited nodes. Answer simple builtin, class and single-signature cases without allocating the visited set. | Retain the old traversal for dependent arrays, nested signatures, unrecognized categories and long pointer chains. A wrong answer can affect exported symbols. |
| [Memory management](patches/memory.patch) | Adjust the default GC heap threshold within memory constraints. On x86-64 Linux, consider cgroup limits and return eligible large anonymous allocations to the OS on explicit free. | Only whole private pages without registered finalizers at depth zero. Preserve explicit GC parameters. More headroom can cost peak RAM. |
| [x86-64 line scanner](patches/amd64-scan.patch) | Clang 19 falls below GNU's version guard for the optimized scanner. Use bounded vector loads for newline, CR, backslash and question mark. Select SSE2 or AVX2 once after a host CPU check. | The final partial vector is scalar. No AVX2 baseline, target flag changes or ARM code changes in this patch. |
| [x86 target attributes](patches/amd64-options.patch) | Repeatedly validating identical target pragmas in intrinsic headers rebuilds option trees. Save a successful validation only with the same pragma, target and optimization nodes. | Require the exact string and a system header, without warnings, errors, secondary attributes or an active optimize pragma. Invalidate on target changes. |

## Left out

- GCC 16.2 already skips namespace levels during a local lookup in gcc/cp/name-lookup.cc. It also frees the PCH definitions buffer in libcpp/pch.cc.
- The old position index assumed 32-bit locations. GCC 16 uses 64-bit locations with 62 available index bits. The experimental replacement is separate from all six patch groups. Changing a public GCC header would require additional plugin and PCH checks.
- The experimental preprocessor cache and host-specific x86-64-v3 builds remain separate. Neither is needed to use the package.
- Accelerator offloading, cross compilation, other languages and multilib are outside this native C/C++ build. The OpenMP test runs on the CPU.

## Что переносим со старой базы

В GCC 16 уже вошли два полезных изменения по поиску имён и освобождению памяти PCH. Их повторный перенос исключён. Для семи файлов проверяем точную исходную и конечную версию. Шесть групп правок затрагивают чтение длинных строк, закрытие файла PCH, видимость типов C++, сборщик мусора, поиск специальных символов и обработку атрибутов функций на x86.

Старый индекс позиций в исходниках нельзя переносить целиком. В GCC 16 номер позиции имеет 64 бита. Его замена пока живёт отдельно. Влияние правок на скорость проверяем раньше длинных тестов совместимости. Сравнение с новой версией обычного GCC проводим на тех же заголовках, библиотеках и настройках проекта.

## Native linker settings in the Debian package

GCC 16.2 chooses between reading a primary `specs` file and calling `init_spec` in `gcc/gcc.cc`. Installing only two sections for the mold fallback in the first experimental package suppressed target defaults, including `--eh-frame-hdr` and `--build-id`. On arm64 the same object code linked into an executable that terminated on a caught C++ exception. Never use the earlier exp1 package for deployment.

Starting with exp2, [the generator](tools/mold-specs) preserves the complete pristine driver dump, checking both linker settings, and substitutes two library patterns only in the existing mold-specific branches. [The regression test](tests/unwind) checks the produced executable and unwinding across a shared library boundary. No code-generation flags or front ends changed in this fix.
