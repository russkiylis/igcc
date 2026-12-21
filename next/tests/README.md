# Checking a native igcc 16.2 package

Use Debian 13 and a regular user account. Run the short timing comparison before a large correctness run. Keep separate directories for every trial. These commands use the build tree created by [the package build](../BUILD.md), the installed package and pristine GCC programs from the same build. Check the package and source before installing.

```sh
arch=$(dpkg --print-architecture)
bash next/tests/release "dist/igcc_0.5.0~exp2_${arch}.deb"
make test-driver
```

A local build uses `igcc_0.5.0~exp2_…` filenames. Use `igcc_0.5.0.exp2_…` for GitHub downloads and the matching checksum files. The version inside both packages is `0.5.0~exp2`.

`release` checks Debian files, aliases, permissions, runtime libraries, ELF architecture, program hashes, the cache key, profile data and source checksums. It compares the corresponding source to the checkout that built the package. `test-driver` uses stand-ins to check argument and version selection. After [installation](../BUILD.md#try-the-package), install CMake, Ninja and ccache for the remaining checks.

```sh
make test
bash next/tests/atomic
bash next/tests/unwind
bash next/tests/unwind-stl
work="$PWD/build/gcc16"
control="$work/vanilla-stage/usr/lib/igcc/toolchains/16"
original="$control/libexec/gcc/$(gcc -dumpmachine)/16"
info=/usr/share/doc/igcc/build-info
out=$(mktemp -d "$PWD/build/qa-XXXXXXXX")
```

With the full amd64 [comparison tools](../tools/extract.py) downloaded under `build/comparison`, test old and new CMake projects and all language switch spellings declared in GNU 16.2. Run this block in Bash. On a machine with only GCC 14 and igcc installed use `older=(14)`.

```bash
older=("13=$PWD/build/comparison/old13/usr/bin" 14 "15=$PWD/build/comparison/old15/usr/bin")
python3 -B next/tests/compat.py "$out/cmake.json" --older "${older[@]}" --info "$info"
python3 -B next/tests/standards.py "$out/cpp.json" --source "$work/src" \
    --original "$original/cc1plus" --older "${older[@]}" --cache --info "$info"
python3 -B next/tests/cdialects.py "$out/c.json" --source "$work/src" \
    --original "$original/cc1" --info "$info"
python3 -B next/tests/edges.py "$out/edges.json" --original "$original" --info "$info"
```

- [CMake](compat.py) checks the actual C and C++ versions, driver resolution, mixed static and shared libraries, interprocedural optimization and a CTest run. PCH and unity builds are disabled.
- [C++](standards.py) compares predefined macros, diagnostics, dependencies, object bytes and program output. It exercises older drivers with their own accepted flags and checks selected non-LTO string interfaces under both libstdc++ ABIs. Consumers in the object exchange test use a common GCC 16 runtime.
- [C](cdialects.py) checks the ISO and GNU C spellings against the original compiler. A spelling accepted by the driver does not imply complete implementation of every feature in that standard.
- [Focused checks](edges.py) include long diagnostics, several line endings, lexer alignments, C++ visibility, positive and negative plugin version checks (including an LTO link), reflection and a separate PCH load. PCH is only a compatibility check. The x86-specific cases also check target attributes and headers.

Run longer upstream checks in an isolated build environment. The differential script only compiles its sample. DejaGNU builds and runs target programs and requires `dejagnu` and `expect`. Account for the disk space used by raw logs. Keep them local.

```sh
python3 -B tests/differential.py "$out/diff.json" --reference "$original" \
    --suite "$work/src/gcc/testsuite" --count 1500 --jobs 4
python3 -B next/tests/upstream.py "$out/upstream" --source "$work/src" \
    --original "$control" --jobs 4 --info "$info"
```

Use `--groups` with the DejaGNU script to select suites. The checker compares the individual outcomes including non-passing results. Equal outcomes can include failures in both compilers. Keep the two counts separate. To verify a saved result, omit the run options and keep the report path and `--info`.

## Как читать результаты

Сначала сверь исходники и deb по контрольным суммам, затем проверь запуск и замерь время. Полную проверку совпадения запускай после коротких замеров. Макросы и флаги сравниваются с соответствующей версией GCC. Тесты CMake собирают проект настоящими драйверами. При проверке разных версий через границу библиотек используется отдельный пример без LTO.

Число совпавших результатов DejaGNU включает исходные ошибки, ожидаемые отказы и неподдерживаемые варианты. Чтобы увидеть разницу, сверяй каждую запись, включая её имя и результат. Сырой журнал может содержать пути к исходникам и диагностические сообщения.
