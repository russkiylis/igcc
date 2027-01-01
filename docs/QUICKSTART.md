# Your first build with igcc

**GNU GCC 16.2 • Debian 13 • amd64 and arm64.** This guide targets the [v0.5.0-exp2](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2) preview. For the GCC 14 package use the [v0.4.0](https://github.com/russkiylis/igcc/blob/v0.4.0/docs/QUICKSTART.md) guide.

[**По-русски ↓**](#по-русски) · [Install](#install-on-debian) · [Terminal](#terminal) · [CMake](#cmake) · [igcc-lab](#faster-rebuilds-with-igcc-lab) · [CLion](#clion) · [Qt Creator](#qt-creator) · [VS Code](#vs-code) · [Options](#options) · [Timing and charts](#timing-and-charts) · [Troubleshooting](#troubleshooting)

**Start with the [tiny example](../examples/first-build/).** It calls C from C++, prints `Hello from C and C++: 42` and runs a test. You can try the same presets in your own project. Your existing GCC build stays usable.

## Install on Debian

Run `dpkg --print-architecture`. From [v0.5.0-exp2](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2), download the matching `igcc` package and its `.deb.sha256` file into `~/Downloads`. Use a fresh download directory if you have an earlier preview there. This replaces a previous igcc package. GCC and the system libraries stay in place. The examples also install Ninja, mold and ccache.

~~~sh
cd "$HOME/Downloads"
deb="igcc_0.5.0.exp2_$(dpkg --print-architecture).deb"
sha256sum -c "$deb.sha256" &&
  sudo apt install "./$deb" cmake ninja-build mold ccache time git python3 curl
igcc -dumpfullversion
ig++ -dumpmachine
~~~

Expect `16.2.0`. The private toolchain lives in `/usr/lib/igcc/toolchains/16`. The commands in `/usr/bin` are `igcc` for C, `ig++` for C++ and linking C++ programs, and `igcc-run` for launching a program with the matching runtime. This last command changes the library search path only for the command and its children. Keep that runtime available after deployment too.

If you see `GLIBCXX_...` or `CXXABI_...` missing, try `igcc-run ./app`. You can also use `igcc-run ctest --test-dir out/manual`. In an IDE, put the private library directory in the **run** configuration's `LD_LIBRARY_PATH`. Print that directory with `dirname "$(ig++ -print-file-name=libstdc++.so.6)"`. Avoid changing the system library or globally exporting the path.

## First run

From a directory where you keep projects, clone once. If you already have a checkout, start in its root and skip the first two lines.

~~~sh
git clone https://github.com/russkiylis/igcc.git
cd igcc
IGCC_REPO="$PWD"
cd examples/first-build
cmake --preset igcc-check
cmake --build --preset igcc-check
igcc-run ctest --preset igcc-check
igcc-run ./out/igcc-check/hello
~~~

Expect one passing test called `answer`. Edit the greeting in `main.cpp` without changing the call to `answer()` and repeat the last three commands. Only the C++ file and the final link should need work. No configuration step is needed after an ordinary source edit. The example needs no Qt installation.

## Terminal

From `examples/first-build`, try the three stages by hand. These commands keep the output in `out/terminal`.

~~~sh
mkdir -p out/terminal
igcc -O2 -Wall -Wextra -c answer.c -o out/terminal/answer.o
IGCC_TRACE=1 IGCC_CACHE=0 ig++ -std=c++17 -O2 -Wall -Wextra -c main.cpp -o out/terminal/main.o
ig++ out/terminal/main.o out/terminal/answer.o -fuse-ld=mold -o out/terminal/hello
igcc-run ./out/terminal/hello
~~~

`-c` creates one object file, `-o` names the output. The last `ig++` command links both objects. For a single standalone `app.cpp`, `ig++ -std=c++20 -O2 app.cpp -o app` does both jobs. Run `./app`.

In a Make project that honors compiler variables, pass `make -j4 CC=igcc CXX=ig++` to a fresh build. For a script that calls `gcc` or `g++` by name, `PATH="/usr/lib/igcc/bin:$PATH" make -j4` selects the package's aliases for that command. Absolute paths in the script still win.

## CMake

**One command prefix for the GCC tools.** With the [optional igcc-env package](../next/environment/) you can keep the project unchanged. Run `igcc-env --check` first to see the path of `cc1plus`. Use a new directory and a preset that leaves compiler selection to the environment.

~~~sh
igcc-env cmake -S . -B build-igcc -G Ninja
igcc-env cmake --build build-igcc -j2
igcc-env --runtime ctest --test-dir build-igcc --output-on-failure
~~~

For a Makefile, use `igcc-env make -j2`. This sets the default compilers and matching GCC tools for that command only. Absolute paths such as `/usr/bin/g++` keep their meaning. The commands below work with the base package alone.

A **preset** is a named set of options. For your project, use either the template below or the manual commands. Choose a fresh build directory for each compiler. [CMake remembers its initial compiler choice](https://cmake.org/cmake/help/latest/envvar/CXX.html).

**With presets.** From the directory containing your project's top-level `CMakeLists.txt`, copy the [template](../examples/first-build/CMakePresets.json) as `CMakeUserPresets.json`. `IGCC_REPO` is the checkout path from the first run. If the file exists, merge the named entries and keep your project's existing settings. Keep `CMakeUserPresets.json` and `out/` local. Skip the copy in `examples/first-build`, which already contains these presets.

~~~sh
cp -n "$IGCC_REPO/examples/first-build/CMakePresets.json" CMakeUserPresets.json
cmake --list-presets
cmake --preset igcc-dev
cmake --build --preset igcc-dev
igcc-run ctest --preset igcc-dev
~~~

| Profile | Use | Output |
|---|---|---|
| `igcc-dev` | Daily work with automatic caching | `out/igcc-dev` |
| `igcc-check` | igcc with the object cache disabled | `out/igcc-check` |
| `gcc-check` | System GCC, often version 14. Check its version before comparing. | `out/gcc-check` |
| `clang-check` | Optional third comparison, requires `clang-19` and a compatible project | `out/clang-check` |

All four select Ninja, four jobs, RelWithDebInfo and mold, with CMake precompiled headers (PCH) and unity builds disabled. Unity combines source files into larger units. The template clears CMake compiler launchers to avoid stacking two caches. Adjust `jobs` and `CMAKE_BUILD_TYPE` together for a fair comparison. Preserve your project's SDK, dependencies and required `-D` settings. [CMake preset format](https://cmake.org/cmake/help/v3.31/manual/cmake-presets.7.html)

**Without presets.** From your project root, configure once, then rebuild as needed.

~~~sh
CC=/usr/bin/igcc CXX=/usr/bin/ig++ cmake -S . -B out/manual -G Ninja \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo -DCMAKE_LINKER_TYPE=MOLD \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON -DCMAKE_UNITY_BUILD=OFF \
  -DCMAKE_EXPORT_COMPILE_COMMANDS=ON
IGCC_CACHE=0 cmake --build out/manual -j4 --verbose
igcc-run ctest --test-dir out/manual --output-on-failure
~~~

`-S .` selects the source directory, `-B` the output directory and `-G` the build tool. `-DNAME=value` sets a CMake variable. For Qt installed outside the system, append e.g. `-DCMAKE_PREFIX_PATH=/opt/Qt/6.8.2/gcc_64` to the configure command, using the actual Qt prefix. `-j4` runs at most four build jobs. Use `--target MyApp` to build one target. CTest runs tests already registered by your project. “No tests were found” gives no evidence of a passing application.

### Build only the application you are editing

A **target** is a named build result, for example the executable `hello` defined by `add_executable(hello ...)`. In the example, list executable targets and build just that one. Using the build preset keeps its cache settings.

~~~sh
ninja -C out/igcc-check -t targets all | grep 'EXECUTABLE_LINKER'
cmake --build --preset igcc-check --target hello
igcc-run ./out/igcc-check/hello
~~~

In your own project replace `hello` with the name before the first colon. With a manual directory use `IGCC_CACHE=0 cmake --build out/manual --target MyApp -j4`. [CMake also accepts multiple names](https://cmake.org/cmake/help/v3.31/manual/cmake.1.html#build-a-project). Dependencies are built automatically. Other tests, tools and plugins may be separate targets. Run the usual full build and tests before delivery.

On our [Qt graph](../releases/0.4.0/github/README.md#выбор-цели-ninja), asking for two example programs saved another 0.95 s across three igcc edits. GCC and Clang also benefited. This is a build setting. Keep the target identical on both sides of a compiler comparison.

### Try the pilot3 compiler

On **Debian 13 amd64** with **igcc 0.5.0 exp2**, pilot3 can speed up large C++ files by spending less time on repeated expression lookups and garbage collection. [Check timings and memory use](../next/experiments/leafpilot/results/). Use an independent profile for this test. Choosing the pilot3 C++ driver bypasses the edits2 driver.

Download the [pilot3 package and matching checksum](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-pilot3) to `~/Downloads`. You can [extract the package without installing it](../next/experiments/leafpilot/addon/#try-it-without-installation) or install it alongside igcc.

~~~sh
(
  cd "$HOME/Downloads" &&
  file=igcc-leafpilot_0.5.1.pilot3_amd64.deb &&
  sha256sum -c "$file.sha256" &&
  sudo apt install "./$file"
)
~~~

From the project root, use a new build directory. The printed frontend path should end in `igcc-leafpilot/libexec/cc1plus`.

~~~sh
cxx=/usr/lib/igcc-leafpilot/bin/ig++
"$cxx" -print-prog-name=cc1plus
cmake -S . -B out/pilot3 -G Ninja \
  -DCMAKE_C_COMPILER=igcc -DCMAKE_CXX_COMPILER="$cxx" \
  -DCMAKE_C_COMPILER_LAUNCHER= -DCMAKE_CXX_COMPILER_LAUNCHER= \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON -DCMAKE_UNITY_BUILD=OFF
/usr/bin/time -f '%e s' cmake --build out/pilot3 -j4
ctest --test-dir out/pilot3 --output-on-failure
~~~

In CLion, Qt Creator or VS Code, keep `igcc` as C compiler and select the absolute `ig++` path above as C++ compiler. If memory is tight, start with `-j2`. To compare, repeat in a second empty directory with `-DCMAKE_CXX_COMPILER=ig++` and the same flags, cache settings and job count. Check that the project actually honors those options. To undo, return to your original profile. Remove the add-on with `sudo apt remove igcc-leafpilot`.

### Rebuild after a shared header changes

Use [igcc-edits](../next/experiments/editcache/) on **Debian 13 amd64** with the exp2 package and ccache installed above. It helps most when many files include the header but only a few use the changed code. A cold cache or a change that affects every file can cost time. [Compare both cases](../next/experiments/editcache/results/).

Download the edits2 `.deb` and its `.deb.sha256` from [the edits2 release](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-edits2) to `~/Downloads`. Install the add-on once.

~~~sh
(
  cd "$HOME/Downloads" &&
  file=igcc-edits_0.5.1.edits2_amd64.deb &&
  sha256sum -c "$file.sha256" &&
  sudo apt install "./$file"
)
~~~

From the project root, choose fresh build and cache directories. Leave out any extra ccache launcher supplied by the project or IDE.

~~~sh
export CCACHE_DIR="$PWD/out/cache-edits2"
mkdir -p "$CCACHE_DIR"
unset IGCC_CACHE CCACHE_DISABLE
cmake -S . -B out/edits2 -G Ninja \
  -DCMAKE_C_COMPILER=/usr/lib/igcc-edits/bin/igcc \
  -DCMAKE_CXX_COMPILER=/usr/lib/igcc-edits/bin/ig++ \
  -DCMAKE_C_COMPILER_LAUNCHER= -DCMAKE_CXX_COMPILER_LAUNCHER= \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON -DCMAKE_UNITY_BUILD=OFF
/usr/bin/time -f '%e s' cmake --build out/edits2 -j4
ccache -s
~~~

**Edit a shared header now.** Repeat the last two commands in the same shell. In `ccache -s` compare how many hits and misses were added. Look for hits under `Preprocessed`. Run the project tests as usual. To compare with the old policy, repeat the exercise in another fresh build and cache with `export IGCC_CACHE=auto` before either build. Keep the edit, build type and concurrency identical. After saving only a `.cpp` file, expect just that file and its downstream steps to run.

In CLion, Qt Creator or VS Code, use both compiler paths above in a separate profile or kit. Set `CCACHE_DIR` in the build environment to the absolute cache path. To switch back, choose the original profile. Remove the optional drivers with `sudo apt remove igcc-edits`. The separate build and cache directories remain yours to keep or delete.

### Faster rebuilds with igcc-lab

On **Debian 13 amd64**, the optional [lab6 preview](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab6) keeps parsed C++ headers in memory between edits. It can follow individual source files and groups with shared headers. Use a trusted local CMake/Ninja project. Install **igcc 0.5.0 exp2** first. Download the lab deb and checksum to `~/Downloads`.

> **Upgrading from lab2 through lab5?** Exit old sessions and start with a new build directory. Lab6 includes the lab3 fix for [stale header selection after a symbolic link is redirected](../next/experiments/search/). A previously built object may still contain the old result.

~~~sh
(
  cd ~/Downloads &&
  sha256sum -c igcc-lab_0.5.1.lab6_amd64.deb.sha256 &&
  sudo apt install ./igcc-lab_0.5.1.lab6_amd64.deb
)
igcc-lab --version
igcc-lab demo --pairs 2
~~~

Start in the directory containing the top-level `CMakeLists.txt`. Keep your normal Qt paths and target choices. The example uses mold with CMake 3.29 or newer. Keep only one compiler launcher. Paste this into a terminal.

~~~sh
cmake -S . -B out/live6 -G Ninja \
  -DCMAKE_C_COMPILER=/usr/bin/igcc \
  -DCMAKE_CXX_COMPILER=/usr/bin/ig++ \
  -DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/igcc-lab-launch \
  -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON -DCMAKE_UNITY_BUILD=OFF \
  -DCMAKE_BUILD_TYPE=Debug -DCMAKE_LINKER_TYPE=MOLD
IGCC_CACHE=0 IGCC_PIPE=0 igcc-lab edit out/live6 -j2 --check --verbose --report out/check6.json
~~~

1. Wait for the prompt. Change a function in a `.cpp` file. Save and press **Enter**. Repeat in the same file, then try another one. The first change may pay the cost of preparing the parser.
2. Use **r** then Enter to discard state and reload the plan. Use **q** then Enter to finish. `--check` pays for an additional direct compile of each successful trial. On a mismatch, the launcher runs the original command and the session ends with a failure. Investigate differences before timing.
3. After quitting, run your tests and start a session without `--check` to time real edits. Pick a new name for each report.

~~~sh
igcc-run ctest --test-dir out/live6 --output-on-failure
IGCC_CACHE=0 IGCC_PIPE=0 igcc-lab edit out/live6 -j2 --report out/session6.json
~~~

**Before a long build.** The lab6 package includes `igcc-lab-plan`. Compare all four plans in your configured build directory to see which files qualify with simple `#ifndef` guards, angle includes or both. The tool reads the database and the beginning of local files without running the compilation commands.

~~~sh
igcc-lab-plan out/live6 --lang en
igcc-lab-plan out/live6 --guards --lang en
igcc-lab-plan out/live6 --angles --lang en
igcc-lab-plan out/live6 --guards --angles --lang en
~~~

For an existing GCC tree with `compile_commands.json`, try `--assume-igxx` to substitute common GNU C++ driver names in memory only. Pass `--json` for counts without paths or command text. Shared files can help a clean build. Individual candidates can help after an edit. Check actual reuse in a session report. [Example with 8,691 commands](../next/headers/COVERAGE.md)

**Choosing the options.** Add `--guards` to `igcc-lab edit` to try the additional header groups. For a specific file, run `igcc-lab-plan out/live6 --guards --keep src/main.cpp` with its real path. If the report says it is eligible, add `--keep src/main.cpp` to both edit sessions. It retains the parser when that file first compiles, even during the first build. The trade-off is an additional idle compiler and potentially hundreds of MiB of RAM. If the file is already in a shared group there is no need for a separate parser. To verify an option change, start a fresh test build with the new options and `--check`.

The default group needs at least three files. Compare `igcc-lab-plan out/live6 --guards --minimum 2` with the default. If pairs help your project, use the same flags for `edit`. In [the large Qt build](../next/angles/RESULTS.md#what-about-all-8691-qt-compilations), 180 of the 218 extra pairs ran in parallel. Measure real rebuilds before keeping the setting.

**Which lab6 switches help?** Try one row at a time. Keep one `-j2` argument in each command. Use the same options for verification and timing, dropping only `--check` and changing the report name.

| If you see this | Try | What to check |
|---|---|---|
| The plan finds more shared files with `--angles` | `--angles --overlap` | A local header starts with `#pragma once` and a literal include like `#include <QMetaType>`. Check `reused` in the report. |
| You edit four C++ files in turn with two jobs | `-j2 --extra-parsers 2` | Up to two extra parsers stay in memory after the first build. In [the original lab5 trial on sdktool](../next/experiments/pool/), 12 edits took 13.95 s instead of 21.44 s. Idle PSS rose from 597 to 1,150 MiB. There was little benefit when finishing one file before moving on. |
| Idle compiler processes use too much memory | `--angles --trim` | Keep one idle copy per shared group. Switching between files can get slower. Check elapsed time and memory together. |

For example, run `IGCC_CACHE=0 IGCC_PIPE=0 igcc-lab edit out/live6 -j2 --angles --overlap --check --report out/angles-check.json`. After checking the results, omit `--check` and use a fresh report. For a clean-build comparison, configure two fresh build trees with identical project options. Ordinary IDE Build actions do not keep this session open. Use the IDE terminal, edit and save normally, then press Enter in that terminal. [Package examples](../next/angles/) · [Prototype on Ryzen and package on Core i3](../next/angles/RESULTS.md)

**Debug builds.** In lab6 the first step of `edit` can already reuse headers across several files with ordinary `-g` and DWARF 4 or 5. With `-g3` each eligible source keeps its own parser. The optional `--overlap` starts the assembler while the compiler is still writing output on some later edits. It needs at least two jobs and an idle slot at launch. A second job can still arrive. This can use more CPU and memory. To test it, add `--overlap` to both `edit` commands above. Use new report names for each run.

The JSON file updates after each step. `served` counts accepted objects, `reused` counts those with existing parser state, and `direct` counts forwarded requests. A clean Debug build may report zero served objects. Try successive edits before drawing conclusions. Each worker may retain several hundred MiB. `-j2` allows two slots. PCH, LTO and unsupported invocations use the configured compiler.

Read the local report with the included `igcc-lab-report`. It handles lab2 through lab6. To read a lab6 report elsewhere, copy `/usr/bin/igcc-lab-report` from this package and run `python3 -I ./igcc-lab-report report.json --details` with Python 3.11 or newer. The older [standalone script](../next/tools/session_report.py) supports reports through lab5.

~~~sh
igcc-lab-report out/session6.json --lang en --details
igcc-lab-report out/check6.json --json > check-summary.json
~~~

The first command shows time and fallback reasons for each step. With lab6, `--details` also explains common reasons in the selected language. When overlap is enabled, it also reports how many bytes reached the assembler before the compiler signalled completion. Measure elapsed time separately. The median covers later successful steps with at least one launcher call. It excludes the first step, failed builds and steps without calls. The total includes all steps and shutdown when recorded. A report from `--check` pays for control compilations. Use a separate session for timings.

- `initial build` means an individual source was compiled normally before the first edit. `edit limit` means this step already used the budget for opening new parsers.
- `unmatched` means the launcher forwarded a command that had no eligible entry. A changed header search (`changed search`) or compiler message (`diagnostic`) can also send a file to the ordinary compiler.
- `mismatch` means an accelerated result differed from the control. Keep using the ordinary compiler. The `different` field tells you whether the difference was in the object, dependencies, status or diagnostics.

The second command keeps totals and counts, without request IDs, object hashes or diagnostic fingerprints. It does not send anything. Check the summary before sharing it. The reader returns 1 for a mismatch or a failed last step and 2 for an invalid report.

To time a single clean Debug build, quit the session and run the following in your disposable build tree. Piping `q` closes the session after its first build. The separate `igcc-lab build` command uses the earlier rules for groups and can be used for a `-g0` comparison.

~~~sh
cmake --build out/live6 --target clean -j2
printf 'q\n' | IGCC_CACHE=0 IGCC_PIPE=0 igcc-lab edit out/live6 -j2 --report out/cold5.json
~~~

**In CLion, Qt Creator or VS Code**, use a separate profile, kit or preset with the same CMake options. Run the interactive command in a terminal on the build host. A normal IDE Build runs the configured compiler outside the session. Keep one build process in charge of that directory at a time. To switch back, exit with **q** and select your regular profile. Before uninstalling the package, remove the launcher setting and reconfigure any profiles that use it. Run `sudo apt remove igcc-lab` to remove just the companion.

For comparisons use a second tree without the launcher. Match options, linkers, targets, job counts and edits. Include startup when reporting a full session. [More flags and limits](../next/debug/) · [Measured builds and edits](../next/debug/RESULTS.md)

### Repack static libraries faster

On Debian 13 amd64 you can try [igcc-archive ar1](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-ar1) independently of the compiler. Start with a project that uses GNU C++, Ninja and ordinary non-LTO static libraries. Follow the [installation and rollback instructions](../next/experiments/archive_index/debian/). In a **new** build folder, add these arguments to the first CMake configure. They also fit the CMake options field in CLion, Qt Creator or VS Code. Leave a project's existing `CMAKE_PROJECT_INCLUDE` intact.

~~~text
-DCMAKE_AR=/usr/bin/ar -DCMAKE_RANLIB=/usr/bin/ranlib -DCMAKE_PROJECT_INCLUDE=/usr/share/igcc-archive/igcc-archive.cmake
~~~

Check `ninja -C build-ar1 -t commands | grep 'igcc-archive/create'`, replacing `build-ar1` with your folder. Compare the same source edits and run your tests. The helper only creates static libraries. Keep this experiment separate from the LLVM recipe below.

If Ninja rebuilds a large `.a` after a local edit, check how much time goes to `ar` and `ranlib`. In [16 linked sdktool edits](../next/experiments/archives/) the complete series fell from **9.43 s to 7.95 s** with LLVM's archive tools. The compiler, linker and all 17 versions of the library matched. This is an optional CMake setting. It also works independently of lab sessions.

On Debian 13 check `command -v llvm-ar-19 llvm-ranlib-19`. If present, append the following to the **first CMake configure** in a new build directory. In an IDE use the CMake options field. In a shell put both flags on the same command line as the other options.

~~~text
-DCMAKE_AR:FILEPATH=/usr/bin/llvm-ar-19 -DCMAKE_RANLIB:FILEPATH=/usr/bin/llvm-ranlib-19
~~~

Verify the actual commands with `ninja -C out/live6 -t commands` and look for the name of your library. A previously configured tree can still use GNU tools even when the CMake cache lists LLVM. Test linking, installation and your project's tests before adopting it. This experiment used ordinary ELF objects. Leave GCC LTO projects on their existing compatible archive tools unless tested separately. Use the previous directory to revert.

**Only for local static libraries.** On [16 Debug edits with lab4](../next/experiments/thin/), ordinary GNU archive tools took 13.32 s in total, ordinary LLVM tools took 10.59 s and LLVM with `--thin` took 10.17 s. A thin archive refers to the original objects. Use it only for private targets that stay in the same build directory, with their object files. The linked example shows a per-target CMake setting. Keep ordinary archives for installation and distribution.

## CLion

1. Open the folder containing `CMakeLists.txt`. In **Settings → Build, Execution, Deployment → Toolchains**, add a Linux toolchain or copy the current one. Choose the actual Debian build host. Set **C Compiler** to `/usr/bin/igcc` and **C++ Compiler** to `/usr/bin/ig++`. Keep the working debugger. Select CMake 3.29+ and Ninja.
2. In **Settings → Build, Execution, Deployment → CMake**, add a profile `igcc` with that toolchain, build type `RelWithDebInfo`, Ninja and a separate build directory `cmake-build-igcc`.
3. Put `-DCMAKE_LINKER_TYPE=MOLD -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON -DCMAKE_UNITY_BUILD=OFF` in **CMake options**. Put `IGCC_CACHE=0` in the profile's **Environment** for a compiler-only comparison. The Run configuration's environment applies to your application.
4. Apply and reload CMake. Select that profile and the program in the Run/Debug selector. In **Build**, choose the action for the selected configuration. For the whole profile use **Build All in igcc**. [Build Project can build every configured profile](https://www.jetbrains.com/help/clion/build-actions.html). Inspect the CMake output for both driver paths. With the template, you can instead use **Find Action → Load CMake Presets** and enable the imported profile in CMake settings. Imported profiles may start disabled.

[JetBrains toolchains](https://www.jetbrains.com/help/clion/how-to-create-toolchain-in-clion.html) · [Profiles](https://www.jetbrains.com/help/clion/cmake-profile.html) · [Presets](https://www.jetbrains.com/help/clion/cmake-presets.html)

## Qt Creator

1. A **kit** groups a compiler, Qt version, debugger and build device. In **Preferences → Kits → Compilers**, add or clone GCC entries, one for C and one for C++. Set their compiler paths to `/usr/bin/igcc` and `/usr/bin/ig++`. Give them distinct names.
2. In **Preferences → Kits**, clone a working Desktop kit for your Qt version. Select the two new compilers. Keep the same device, ABI, Qt version and debugger. Name the kit `Desktop igcc`.
3. Under **Projects → Build & Run**, activate that kit. Choose **Build**, set a new build directory, e.g. `build-qt-igcc`. Under **Initial Configuration** check `CMAKE_C_COMPILER` and `CMAKE_CXX_COMPILER`. Add `CMAKE_LINKER_TYPE=MOLD`, `CMAKE_DISABLE_PRECOMPILE_HEADERS=ON` and `CMAKE_UNITY_BUILD=OFF` as separate entries. Put `IGCC_CACHE=0` in the **build environment** for a comparison.
4. Run CMake. If you want just one program, select it under [Build Steps](https://doc.qt.io/qtcreator/creator-build-settings-cmake.html#cmake-build-steps). Build and inspect **Compile Output**. If the old compiler is cached, start with another empty build directory. With the preset template, **Build → Reload CMake Presets** is another way to load the configurations.

For legacy qmake projects, use a separate build folder, run `qmake6 ../app.pro QMAKE_CC=/usr/bin/igcc QMAKE_CXX=/usr/bin/ig++ QMAKE_LINK=/usr/bin/ig++` and then `make -j4`. Replace `app.pro` with the project file and use the qmake executable matching your Qt version. For a shared library also set `QMAKE_LINK_SHLIB=/usr/bin/ig++`. Qt tools such as `moc` and `rcc` still generate source and resources.

[qmake variables](https://doc.qt.io/qt-6/qmake-variable-reference.html) · [Qt Creator compilers](https://doc.qt.io/qtcreator/creator-tool-chains.html) · [Kits](https://doc.qt.io/qtcreator/creator-targets.html) · [CMake presets](https://doc.qt.io/qtcreator/creator-build-settings-cmake-presets.html)

## VS Code

1. Install Microsoft's **CMake Tools** and **C/C++** extensions in the environment that builds the project. For a remote Debian session, open the remote folder with `CMakeLists.txt`.
2. Save the preset template as described above. In workspace settings set `cmake.useCMakePresets` to `always`. This also covers projects with only `CMakeUserPresets.json`.
3. Open the command palette with `Ctrl+Shift+P`. Run **CMake: Select Configure Preset** → `igcc-dev`, **CMake: Configure**, **CMake: Select Build Preset** → `igcc-dev` and **CMake: Build**.
4. For one program use [CMake: Build Target](https://github.com/microsoft/vscode-cmake-tools/blob/main/docs/build.md#build-a-single-target). Check the CMake output and run `ctest --preset igcc-dev` in the integrated terminal. Changing only `compilerPath` in `c_cpp_properties.json` configures IntelliSense. The selected CMake preset controls the actual build.

[Microsoft's preset guide](https://github.com/microsoft/vscode-cmake-tools/blob/main/docs/cmake-presets.md)

## Options

**Where does a setting go?** In `IGCC_CACHE=0 cmake --build out/manual -j4`, the first part is an environment variable for the build process. In `cmake -S . -B out/manual -DCMAKE_BUILD_TYPE=Debug`, `-D` sets a CMake variable during configuration. On an `ig++` command line, `-DDEBUG=1` defines a C/C++ macro. Setting `-DIGCC_CACHE=0` in CMake does not tell igcc to switch off its cache.

| Driver environment | Default and effect |
|---|---|
| `IGCC_TRACE=1` | Print the decision for each invocation to standard error. Off by default. |
| `IGCC_CACHE=auto` | Use ccache for ordinary eligible `-c -MD` commands. `1` also tries other eligible compilations. `0` turns off igcc's cache launcher. External launchers can still run. |
| `IGCC_CACHE=adaptive` | Default for [igcc-edits](../next/experiments/editcache/) from edits2. An existing object older than the source selects dependency mode. Other eligible `-MD` commands allow preprocessor fallback. A newer source can save work on a miss. Dates never grant hits. |
| `IGCC_CACHE=preprocess` | With the [edits driver](../next/experiments/editcache/) or a current source build, let ccache try its preprocessor fallback on eligible `-c -MD` commands. The released 0.5.0 exp2 driver predates this option. |
| `IGCC_PIPE=auto` | For ordinary builds with debug info, pass assembly to the assembler through a pipe. `1` also tries eligible builds without debug info. `0` stops igcc adding `-pipe`. |
| `IGCC_LD=auto` | Keeps GCC's default linker, as does `system`. Use `mold`, `bfd`, `gold` or `lld` if installed. An explicit project linker wins. |
| `IGCC_DISABLE=1` | Forwards this invocation to the unversioned system compiler. This can change the GCC version. |
| `IGCC_GCC=16` | Default private compiler. Values `13`, `14`, `15` or `system` invoke the corresponding external driver. |
| `IGCC_COMPAT_BIN` | Absolute directory containing the selected earlier `gcc-N` and `g++-N`. Defaults to `/usr/bin`. |

The presets set their own environment and request mold explicitly. To change a preset's environment edit the local JSON. To compare with the default system linker, remove `CMAKE_LINKER_TYPE` from a copy of the template and use fresh build trees. With an external ccache launcher, use `IGCC_CACHE=0`. Inspect `ccache -s` before and after a build to see actual hits. These statistics can include other projects.

~~~sh
grep -E '^CMAKE_(C|CXX)_COMPILER:' out/igcc-check/CMakeCache.txt
IGCC_TRACE=1 IGCC_CACHE=0 ig++ -g -c main.cpp -o out/igcc-check/probe.o
~~~

Look for `frontend=/usr/lib/igcc/toolchains/16 cache=off pipe=added linker=none`. A response file or a custom compiler setup may disable automatic options. `frontend=system` indicates a separate system or compatibility compiler.

### Select an older C++ mode or GCC

GCC 16 defaults to GNU C++20. `-std=c++17` selects that language mode on the same engine. A project pinned to a particular compiler can use `ig++-13` or `igcc-13`, provided GCC 13 is installed. The suffix wins over `IGCC_GCC`. A missing driver gives an error and status 127. The older drivers get their own headers, defaults and back end. The accelerations in this release apply to 16.

~~~sh
ig++ -std=c++17 -fsyntax-only main.cpp
ig++-13 -dumpfullversion
IGCC_GCC=14 ig++ -dumpfullversion
~~~

To unpack Debian toolchains locally, run this from the igcc checkout. Use a new directory. The [extractor](../next/tools/extract.py) checks package hashes. Set the same `IGCC_COMPAT_BIN` when configuring and building your project. Debian 13 normally provides GCC 14. In a fresh CMake directory use `CC=igcc-13 CXX=ig++-13`. Rebuild modules, LTO objects, PCH and plugins for every compiler switch.

~~~sh
python3 next/tools/extract.py --compat 13 15 --into "$HOME/igcc-compat"
IGCC_COMPAT_BIN="$HOME/igcc-compat/old13/usr/bin" ig++-13 -dumpfullversion
IGCC_COMPAT_BIN="$HOME/igcc-compat/old15/usr/bin" ig++-15 -dumpfullversion
~~~

| Common compiler option | What it changes |
|---|---|
| `-std=c++20`, `-Wall -Wextra` | Select the language version and enable common warnings. |
| `-O0`, `-Og`, `-O2`, `-O3` | From little optimization through debugger-friendly optimization to stronger optimization. Higher levels can take longer to compile. Check actual flags in `compile_commands.json`. |
| `-g`, `-g0` | Emit or omit debug information. Debug, Release and RelWithDebInfo are CMake configurations. Projects can override their flags. |
| `-Iinc`, `-DNAME=1` | Find headers under `inc` and define a macro. |
| `-Llib`, `-lfoo`, `-fuse-ld=mold` | Search `lib` for libraries, link `foo` and select mold. Place libraries after the objects that use them. |
| `-MD`, `-MMD` | Also write header dependencies so build tools can rebuild affected files. `-MMD` skips system headers. Ninja with CMake normally handles this. |

In a CMake project use `target_compile_features`, `target_compile_options`, `target_compile_definitions`, `target_include_directories` and `target_link_libraries` on the relevant target. Switching compilers alone does not require rewriting `CMakeLists.txt`. [GCC options](https://gcc.gnu.org/onlinedocs/gcc-14.2.0/gcc/Option-Summary.html) · [CMake build targets](https://cmake.org/cmake/help/v3.31/manual/cmake-buildsystem.7.html)

## Timing and charts

**Which part of a rebuild should you speed up?** [Record a single Ninja build](../next/results/ninja/#measure-your-build) with two commands around your usual build. You can see how long the compiler and static libraries ran alone or in parallel. The optional JSON summary leaves out project paths and command lines.

**Time one build.** Use the configured `out/manual` tree above. Edit a source first if you want a rebuild. For a clean sample configure a new directory and time its first build. Keep logs outside the source tree.

~~~sh
logs=$(mktemp -d)
echo "$logs"
date -Is >"$logs/date.txt"
git rev-parse HEAD >"$logs/revision.txt"
IGCC_CACHE=0 /usr/bin/time -f 'wall=%e s  max_rss=%M KiB  status=%x' \
  -o "$logs/time.txt" cmake --build out/manual -j4 --verbose >"$logs/build.log" 2>&1
cat "$logs/time.txt"
igcc-run ctest --test-dir out/manual --output-on-failure
~~~

Use `wall` for elapsed seconds. `max_rss` is a peak for one process. Parallel jobs may use more RAM in total. Check `status=0` and the tests. Skip the Git line outside a repository. Note changes since the commit, CPU, compiler versions, target, job count and flags. Copy the logs somewhere permanent if needed. Commands and errors can contain sensitive information.

**Compare your own project.** The optional [igcc-pilot](../pilot/README.md) package manages two independent CMake/Ninja builds. Allow disk space for both. Install it once on the same Debian host.

~~~sh
(
  cd "$HOME/Downloads" &&
  sha256sum -c igcc-pilot_0.2.0_all.deb.sha256 &&
  sudo apt install ./igcc-pilot_0.2.0_all.deb
)
control="$HOME/igcc-control"
python3 "$IGCC_REPO/next/tools/extract.py" --only-gcc16 --into "$control"
if [ -d "$control/binutils" ]; then
  export LD_LIBRARY_PATH="$control/binutils/usr/lib/aarch64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
~~~

Start in `examples/first-build` or the root of your project. Pick an unused directory outside your sources. `init` already builds two clean pairs, alternating which compiler runs first. On a one-hour project that is **four builds**. Try the example first.

~~~sh
trial="$HOME/igcc-first-01"
igcc-run igcc-pilot init . "$trial" --gcc-bin "$control/new16/usr/bin" --config RelWithDebInfo -j4 --rounds 2 --no-cache --test --exclude out
~~~

Now change just the greeting in `main.cpp` and save. Run the following after each new edit. Let both builds finish before typing the next change.

~~~sh
igcc-run igcc-pilot run "$trial"
igcc-pilot report "$trial"
python3 "$IGCC_REPO/tools/igcc_bars.py" "$trial/share.json" "$trial/times.svg" --lang en
~~~

Open `times.svg` in a browser. Shorter is faster. Each group has its own scale. The percentage compares waiting time to GCC. For example, going from 10 s to 8 s gives −20%. A plus sign means the build took longer. [Data for this small example](results/first-build/share.json) show how the report works. Timings at this scale are noisy.

![GCC and igcc elapsed times for two clean pairs and a single source edit](results/first-build/times-en.svg)

- **Clean** compares median wall times. **New edits** compares totals for previously unseen changes. The ratio is GCC time divided by igcc time. For example, 12 s vs 9 s gives 1.33× and saves 25% of elapsed time.
- Running again without changes measures an idle build. Reusing an earlier version may measure a warm cache. The chart excludes both. Try a `.cpp`, a private header and a widely included header separately. You can label a header with `run "$trial" --kind private` or `--kind public`.
- The timer covers Ninja, generators and linking. Initial configuration and CTest are separate. Keep the same machine, project settings, linker and parallelism. Pilot disables PCH and by default unity builds. `--no-cache` turns off both caches. Replace it with `--gcc-cache` to enable both. Omitting both options enables ccache only on igcc. Use a new trial for different settings.
- Drop `--test` if there are no registered tests. Use `--target MyApp` for a specific build target, `--linker system` to leave linking to GCC, and repeat `-D` for your project settings. `--exclude out` skips an existing output directory when looking for source changes. Exclude only generated files.
- If `run` fails, inspect `logs/`, fix the problem, then use `igcc-run igcc-pilot run "$trial" --sync` to resynchronize both trees outside the timed comparison. If `init` fails, start in another empty location. Review `share.json` before sharing. Keep `private.json`, source, caches and logs private. There is no automatic upload.

## Troubleshooting

**Wrong compiler or no change in timing.** Check the driver paths, `IGCC_TRACE=1`, the actual commands with `--verbose` and whether Ninja had any work. Ensure the IDE uses the build environment. Compare the same failing command with `IGCC_DISABLE=1`. A successful compile alone says little about application behavior. Run your application and tests.

**Optional local error log.** The [igcc-log installation guide](../feedback/README.md) covers the separate `igcc-log_0.3.1_amd64.deb` or `arm64` package and a no-install method. For an installed logger add the following to a fresh diagnostics profile. Leave it off during timing.

~~~sh
CC=/usr/bin/igcc CXX=/usr/bin/ig++ cmake -S . -B out/diagnostics -G Ninja \
  -DCMAKE_C_COMPILER_LAUNCHER=/usr/bin/igcc-log \
  -DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/igcc-log
cmake --build out/diagnostics -j4
igcc-log --summary
~~~

It records failures locally under `$XDG_STATE_HOME/igcc/events` or `~/.local/state/igcc/events`. Give `IGCC_LOG_DIR` an absolute directory for both the build and summary. `IGCC_LOG_WARNINGS=1` includes warnings. `IGCC_LOG_DETAIL=1` may store names, paths and code fragments. Review before sharing.

**Go back to GCC.** Select your old profile or configure `gcc-check` and build there. Remove optional packages with `sudo apt remove igcc-pilot igcc-log` if installed, then `sudo apt remove igcc`. Keep any trial results you need. You can then remove only the output and trial directories you created for this exercise.

[Back to the project](../README.md)

# По-русски

**GNU GCC 16.2 • Debian 13 • amd64 и arm64.** Здесь описана предварительная версия [v0.5.0-exp2](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2). Если у тебя пакет на GCC 14, открой руководство [v0.4.0](https://github.com/russkiylis/igcc/blob/v0.4.0/docs/QUICKSTART.md).

[English ↑](#your-first-build-with-igcc) · [Установка](#установка-на-debian) · [Терминал](#терминал) · [CMake](#настройка-cmake) · [igcc-lab](#быстрая-пересборка-с-igcc-lab) · [CLion](#настройка-clion) · [Qt Creator](#настройка-qt-creator) · [VS Code](#настройка-vs-code) · [Флаги](#флаги-и-переменные) · [Время и графики](#замеры-и-графики) · [Ошибки и откат](#ошибки-и-откат)

**Начни с [маленького проекта](../examples/first-build/).** Он вызывает функцию на C из C++, печатает `Hello from C and C++: 42` и проверяет ответ тестом. Можно пройти весь путь без Qt, а потом перенести настройки в свой проект. Старая сборка на GCC останется рабочей.

## Установка на Debian

Выполни `dpkg --print-architecture`. На странице [v0.5.0-exp2](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2) скачай в `~/Downloads` пакет `igcc` для своей архитектуры и соседний файл `.deb.sha256`. Если там уже есть старый пакет с тем же именем, выбери чистую папку. Установка обновляет предыдущий igcc. Системный GCC и его библиотеки остаются на месте. Для примеров понадобятся также Ninja, mold и ccache.

~~~sh
cd "$HOME/Downloads"
deb="igcc_0.5.0.exp2_$(dpkg --print-architecture).deb"
sha256sum -c "$deb.sha256" &&
  sudo apt install "./$deb" cmake ninja-build mold ccache time git python3 curl
igcc -dumpfullversion
ig++ -dumpmachine
~~~

Первая проверка должна показать `16.2.0`. Сам GCC лежит в `/usr/lib/igcc/toolchains/16`. В `/usr/bin` есть команды `igcc` для C, `ig++` для C++ и линковки программ на C++, а также `igcc-run` для запуска со свежими библиотеками. Последняя команда меняет пути поиска только для запущенной программы и её дочерних процессов. При переносе программы на другой компьютер проверь доступность библиотек там.

При ошибке запуска с `GLIBCXX_...` или `CXXABI_...` попробуй `igcc-run ./app` или `igcc-run ctest --test-dir out/manual`. В IDE добавь каталог библиотек в `LD_LIBRARY_PATH` конкретной конфигурации **запуска**. Его покажет `dirname "$(ig++ -print-file-name=libstdc++.so.6)"`. Системную библиотеку оставь на месте.

## Первый запуск

Перейди в папку, где держишь проекты. Если igcc уже скачан через Git, открой корень его репозитория и пропусти первые две команды.

~~~sh
git clone https://github.com/russkiylis/igcc.git
cd igcc
IGCC_REPO="$PWD"
cd examples/first-build
cmake --preset igcc-check
cmake --build --preset igcc-check
igcc-run ctest --preset igcc-check
igcc-run ./out/igcc-check/hello
~~~

Должен пройти один тест `answer`. Поменяй текст приветствия в `main.cpp`, оставь вызов `answer()` и повтори последние три команды. Должны пересобраться один файл C++ и исполняемая программа. После обычной правки исходника заново настраивать CMake не нужно. Переменная `IGCC_REPO` хранит путь к репозиторию в этом терминале. Если откроешь новый, задай её заново.

## Терминал

В `examples/first-build` можно вручную собрать тот же пример по шагам. Результат попадёт в `out/terminal`.

~~~sh
mkdir -p out/terminal
igcc -O2 -Wall -Wextra -c answer.c -o out/terminal/answer.o
IGCC_TRACE=1 IGCC_CACHE=0 ig++ -std=c++17 -O2 -Wall -Wextra -c main.cpp -o out/terminal/main.o
ig++ out/terminal/main.o out/terminal/answer.o -fuse-ld=mold -o out/terminal/hello
igcc-run ./out/terminal/hello
~~~

Флаг `-c` просит получить отдельный объектный файл, `-o` задаёт имя результата. Последний вызов `ig++` связывает два объекта в программу. Если есть единственный `app.cpp`, достаточно `ig++ -std=c++20 -O2 app.cpp -o app`, затем `./app`.

Для Makefile с поддержкой переменных компилятора попробуй `make -j4 CC=igcc CXX=ig++` в чистом дереве сборки. Если скрипт ищет `gcc` и `g++` по имени, `PATH="/usr/lib/igcc/bin:$PATH" make -j4` подключит их версии из пакета только для этой команды. Прописанные в скрипте абсолютные пути останутся прежними.

## Настройка CMake

**Как выбрать комплект GCC одной командой.** Если установил [дополнение igcc-env](../next/environment/#по-русски), сначала посмотри путь к `cc1plus` через `igcc-env --check`. Выбери новую папку сборки. Если используешь пресет, проверь, что в нём не указан другой компилятор.

~~~sh
igcc-env cmake -S . -B build-igcc -G Ninja
igcc-env cmake --build build-igcc -j2
igcc-env --runtime ctest --test-dir build-igcc --output-on-failure
~~~

Для Makefile используй `igcc-env make -j2`. Выбор компиляторов и вспомогательных программ действует только на эту команду. Явный путь вроде `/usr/bin/g++` по-прежнему запускает системный компилятор. Все примеры ниже работают и с одним базовым пакетом.

**Пресет** — именованный набор настроек. Выбери один из двух способов ниже. Заведи для каждого компилятора свой каталог сборки. [CMake запоминает первоначальный выбор компилятора](https://cmake.org/cmake/help/latest/envvar/CXX.html).

**Через пресет.** Открой папку своего проекта с главным `CMakeLists.txt`. Скопируй [шаблон](../examples/first-build/CMakePresets.json) под именем `CMakeUserPresets.json`. Если файл уже есть, перенеси нужные записи вручную с учётом наследования и сохрани свои настройки. `CMakeUserPresets.json` и `out/` оставь локально. В учебном примере шаблон уже подключён, повторно копировать его туда не нужно.

~~~sh
cp -n "$IGCC_REPO/examples/first-build/CMakePresets.json" CMakeUserPresets.json
cmake --list-presets
cmake --preset igcc-dev
cmake --build --preset igcc-dev
igcc-run ctest --preset igcc-dev
~~~

| Профиль | Для чего | Куда пишет |
|---|---|---|
| `igcc-dev` | Повседневная работа с автоматическим кешем | `out/igcc-dev` |
| `igcc-check` | Проверка igcc с отключённым кешем объектов | `out/igcc-check` |
| `gcc-check` | Обычный GCC с теми же настройками | `out/gcc-check` |
| `clang-check` | Дополнительное сравнение с Clang, нужен пакет `clang-19` и поддержка в проекте | `out/clang-check` |

Везде используются Ninja, четыре параллельные задачи, RelWithDebInfo и mold. Предкомпилированные заголовки (PCH) и сборка групп исходников одним вызовом (unity) в CMake отключены. Шаблон сбрасывает внешние программы запуска компилятора, чтобы два кеша не мешали друг другу. Для сравнения меняй `jobs` и `CMAKE_BUILD_TYPE` одинаково во всех профилях. Перенеси настройки своего SDK, библиотек и нужные параметры `-D`. [Формат пресетов CMake](https://cmake.org/cmake/help/v3.31/manual/cmake-presets.7.html)

**Вручную.** Из корня проекта один раз настрой сборку. Дальше запускай только сборку и тесты.

~~~sh
CC=/usr/bin/igcc CXX=/usr/bin/ig++ cmake -S . -B out/manual -G Ninja \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo -DCMAKE_LINKER_TYPE=MOLD \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON -DCMAKE_UNITY_BUILD=OFF \
  -DCMAKE_EXPORT_COMPILE_COMMANDS=ON
IGCC_CACHE=0 cmake --build out/manual -j4 --verbose
igcc-run ctest --test-dir out/manual --output-on-failure
~~~

`-S .` указывает на текущую папку с исходниками, `-B` на папку для результата, `-G` выбирает систему сборки. `-DИМЯ=значение` задаёт переменную CMake. Если Qt установлен отдельно, допиши к первой команде, например, `-DCMAKE_PREFIX_PATH=/opt/Qt/6.8.2/gcc_64` со своим путём к Qt. `-j4` разрешает до четырёх параллельных задач. Добавь `--target MyApp` к команде сборки для одной цели. CTest запустит зарегистрированные в проекте тесты. Строка “No tests were found” означает, что проверять было нечего.

### Как пересобрать только нужную программу

**Цель** — это имя того, что ты собираешь. Например, строка `add_executable(hello ...)` в CMake создаёт цель `hello`. В учебном проекте выведи список программ и собери только её. Команда с `--preset` сохраняет и настройки кеша этого профиля.

~~~sh
ninja -C out/igcc-check -t targets all | grep 'EXECUTABLE_LINKER'
cmake --build --preset igcc-check --target hello
igcc-run ./out/igcc-check/hello
~~~

В своём проекте подставь вместо `hello` имя до двоеточия. При ручной настройке используй `IGCC_CACHE=0 cmake --build out/manual --target MyApp -j4`. [CMake принимает и несколько имён](https://cmake.org/cmake/help/v3.31/manual/cmake.1.html#build-a-project) через пробел. Зависимости цели соберутся автоматически. Тесты, плагины и вспомогательные программы могут быть отдельными целями. Перед сдачей изменений выполни привычную полную сборку и тесты.

На [нашем примере с Qt](../releases/0.4.0/github/README.md#выбор-цели-ninja) выбор двух программ сэкономил ещё 0,95 с в сумме трёх правок на igcc. GCC и Clang тоже получили выигрыш. Это эффект настройки сборки. При сравнении компиляторов указывай одну и ту же цель с обеих сторон.

### Как попробовать pilot3

На **Debian 13 amd64** с **igcc 0.5.0 exp2** можно попробовать pilot3. При обработке больших файлов C++ он экономит время на повторном поиске выражений и очистке памяти. [Сколько времени и памяти потребовалось](../next/experiments/leafpilot/results/#по-русски). Заведи отдельный профиль сборки. При выборе драйвера C++ из pilot3 драйвер edits2 для этого языка не используется.

Скачай [пакет pilot3 и файл с его контрольной суммой](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-pilot3) в `~/Downloads`. Пакет можно [распаковать без установки](../next/experiments/leafpilot/addon/#try-it-without-installation) или установить рядом с igcc.

~~~sh
(
  cd "$HOME/Downloads" &&
  file=igcc-leafpilot_0.5.1.pilot3_amd64.deb &&
  sha256sum -c "$file.sha256" &&
  sudo apt install "./$file"
)
~~~

Запусти из корня проекта с новым каталогом сборки. Путь к фронтенду должен заканчиваться на `igcc-leafpilot/libexec/cc1plus`.

~~~sh
cxx=/usr/lib/igcc-leafpilot/bin/ig++
"$cxx" -print-prog-name=cc1plus
cmake -S . -B out/pilot3 -G Ninja \
  -DCMAKE_C_COMPILER=igcc -DCMAKE_CXX_COMPILER="$cxx" \
  -DCMAKE_C_COMPILER_LAUNCHER= -DCMAKE_CXX_COMPILER_LAUNCHER= \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON -DCMAKE_UNITY_BUILD=OFF
/usr/bin/time -f '%e s' cmake --build out/pilot3 -j4
ctest --test-dir out/pilot3 --output-on-failure
~~~

В CLion, Qt Creator или VS Code оставь `igcc` для C, а для C++ укажи полный путь к `ig++` из примера. Если памяти мало, начни с `-j2`. Для сравнения повтори сборку в другом пустом каталоге с `-DCMAKE_CXX_COMPILER=ig++` и теми же флагами, настройками кеша и числом задач. Убедись, что проект учитывает эти параметры. Для отката вернись к старому профилю. Само дополнение можно удалить командой `sudo apt remove igcc-leafpilot`.

### Пересборка после изменения общего заголовка

На **Debian 13 amd64** к установленным выше exp2 и ccache можно добавить [igcc-edits](../next/experiments/editcache/#по-русски). Больше всего это помогает, когда общий заголовок подключают десятки файлов, а исправленную часть используют единицы. Первая сборка и изменения, затронувшие все файлы, могут занять больше времени. [Посмотреть оба случая](../next/experiments/editcache/results/#по-русски).

Скачай из [релиза edits2](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-edits2) пакет `.deb` и соседний файл `.deb.sha256` в `~/Downloads`. Установи дополнение один раз.

~~~sh
(
  cd "$HOME/Downloads" &&
  file=igcc-edits_0.5.1.edits2_amd64.deb &&
  sha256sum -c "$file.sha256" &&
  sudo apt install "./$file"
)
~~~

В корне проекта выбери новые папки для сборки и кеша. Отключи дополнительный запуск ccache в проекте и IDE.

~~~sh
export CCACHE_DIR="$PWD/out/cache-edits2"
mkdir -p "$CCACHE_DIR"
unset IGCC_CACHE CCACHE_DISABLE
cmake -S . -B out/edits2 -G Ninja \
  -DCMAKE_C_COMPILER=/usr/lib/igcc-edits/bin/igcc \
  -DCMAKE_CXX_COMPILER=/usr/lib/igcc-edits/bin/ig++ \
  -DCMAKE_C_COMPILER_LAUNCHER= -DCMAKE_CXX_COMPILER_LAUNCHER= \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON -DCMAKE_UNITY_BUILD=OFF
/usr/bin/time -f '%e s' cmake --build out/edits2 -j4
ccache -s
~~~

**Теперь измени общий заголовок.** Повтори последние две команды в том же терминале. В выводе `ccache -s` сравни, сколько добавилось попаданий и промахов. Строка `Preprocessed` показывает попадания после препроцессора. Запусти обычные тесты проекта. Чтобы сравнить с прежней стратегией, повтори опыт в двух других пустых папках для сборки и кеша. До первой сборки задай `export IGCC_CACHE=auto`. Оставь те же правку, тип сборки и число задач. Если меняешь только `.cpp`, обычно пересоберутся один объект и зависящие от него цели.

В CLion, Qt Creator или VS Code заведи отдельный профиль или комплект с обоими путями к компиляторам из примера. В окружении сборки задай `CCACHE_DIR` с абсолютным путём к кешу. Для отката выбери прежний профиль. Пакет дополнения удаляется командой `sudo apt remove igcc-edits`. Свои папки сборки и кеша можно оставить или удалить отдельно.

### Быстрая пересборка с igcc-lab

На **Debian 13 amd64** установи основной **igcc 0.5.0 exp2** по инструкции выше. Скачай дополнение [lab6](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab6) и его файл `.sha256` в `~/Downloads`. Оно оставляет разобранные заголовки C++ в памяти между правками. Команда `edit` сама подхватывает подходящие файлы. Используй её на доверенном локальном проекте с CMake и Ninja.

> **Обновляешься с lab2–lab5?** Закрой старые сеансы и создай новую папку сборки. В lab6 входит исправление lab3 для [ошибки при смене ссылки на заголовок](../next/experiments/search/#по-русски). В старой папке мог остаться объект с устаревшим результатом.

~~~sh
(
  cd ~/Downloads &&
  sha256sum -c igcc-lab_0.5.1.lab6_amd64.deb.sha256 &&
  sudo apt install ./igcc-lab_0.5.1.lab6_amd64.deb
)
igcc-lab --version
igcc-lab demo --pairs 2
~~~

Открой терминал в папке с главным `CMakeLists.txt`. Сохрани свои пути к Qt, зависимости и настройки сборки. В примере используется mold с CMake 3.29 или новее. Оставь только один запускатель компилятора.

~~~sh
cmake -S . -B out/live6 -G Ninja \
  -DCMAKE_C_COMPILER=/usr/bin/igcc \
  -DCMAKE_CXX_COMPILER=/usr/bin/ig++ \
  -DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/igcc-lab-launch \
  -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON -DCMAKE_UNITY_BUILD=OFF \
  -DCMAKE_BUILD_TYPE=Debug -DCMAKE_LINKER_TYPE=MOLD
IGCC_CACHE=0 IGCC_PIPE=0 igcc-lab edit out/live6 -j2 --check --verbose --report out/check6.json
~~~

1. Дождись приглашения в терминале. Измени тело функции в файле `.cpp`, сохрани и нажми **Enter**. Повтори в том же файле и попробуй соседний. При первой правке может уйти время на подготовку разбора.
2. Для сброса состояния нажми **r** и Enter. Для выхода нажми **q** и Enter. Ключ `--check` дополнительно компилирует каждый принятый объект обычным способом. При несовпадении запускается исходная команда, сессия завершается с ошибкой. Разберись с отличиями перед замерами.
3. После выхода проверь проект его собственными тестами. Для замеров запусти сессию без `--check`. Каждый раз указывай новое имя отчёта.

~~~sh
igcc-run ctest --test-dir out/live6 --output-on-failure
IGCC_CACHE=0 IGCC_PIPE=0 igcc-lab edit out/live6 -j2 --report out/session6.json
~~~

**Перед долгой сборкой.** В lab6 уже есть `igcc-lab-plan`. В настроенной папке своего проекта сравни четыре плана. Так видно, какие файлы добавляет каждый из флагов и что даёт их сочетание. Команда прочитает базу и начало локальных файлов, покажет причины отказов и количество подходящих групп. Компиляция не запускается.

~~~sh
igcc-lab-plan out/live6 --lang ru
igcc-lab-plan out/live6 --guards --lang ru
igcc-lab-plan out/live6 --angles --lang ru
igcc-lab-plan out/live6 --guards --angles --lang ru
~~~

Если есть только каталог сборки GCC с `compile_commands.json`, добавь `--assume-igxx`. Команда заменит обычные имена драйвера GNU C++ только в памяти. С `--json` получишь числа без путей и текста команд. Группы могут помочь при сборке с нуля, одиночные файлы — после правок. Реальное число повторов смотри в отчёте сессии. [Пример на 8 691 команде](../next/headers/COVERAGE.md#по-русски)

**Как выбрать флаги.** Добавь `--guards` к `igcc-lab edit`, чтобы попробовать общие заголовки с простым `#ifndef`. Если заранее знаешь, какой файл будешь править, подставь его путь в `igcc-lab-plan out/live6 --guards --keep src/main.cpp --lang ru`. Если файл подходит, добавь `--keep src/main.cpp` к обеим командам редактирования. Компилятор сохранит разбор при первом обращении к файлу, в том числе во время сборки с нуля. За это платим дополнительным процессом в памяти. Он может занимать сотни МиБ. Если файл уже попал в общую группу, отдельный процесс не нужен. Новую комбинацию флагов сначала проверь с `--check` в свежей папке.

Обычно в группу нужно хотя бы три файла. Сравни `igcc-lab-plan out/live6 --guards --minimum 2` с обычным планом. Если добавились полезные пары, попробуй те же флаги для `edit`. В [большой сборке Qt](../next/angles/RESULTS.md#по-русски) у 180 из 218 новых пар компиляции шли одновременно. Перед выбором настроек замерь реальные пересборки.

**Какие флаги lab6 попробовать?** Выбери одну строку таблицы. Указывай `-j2` только один раз. Для замера оставь те же параметры, убери `--check` и задай новое имя отчёта.

| Ситуация | Что добавить | Что смотреть |
|---|---|---|
| С `--angles` план находит больше файлов с общей частью | `--angles --overlap` | Локальный заголовок начинается с `#pragma once` и строки вроде `#include <QMetaType>`. Смотри на `reused` в отчёте. |
| Собираешь в два потока и часто переключаешься между четырьмя файлами C++ | `-j2 --extra-parsers 2` | После первой сборки в памяти останутся до двух дополнительных разборов. В [опыте с lab5 на sdktool](../next/experiments/pool/#по-русски) 12 правок заняли 13,95 с вместо 21,44 с. PSS между сборками вырос с 597 до 1 150 МиБ. Если заканчивать один файл перед переходом к следующему, выигрыша почти нет. |
| Между сборками компилятор занимает слишком много памяти | `--angles --trim` | На группу с одинаковыми заголовками останется одна свободная копия. Переключение между файлами может замедлиться. Измерь и время, и память. |

Для проверки запусти `IGCC_CACHE=0 IGCC_PIPE=0 igcc-lab edit out/live6 -j2 --angles --overlap --check --report out/angles-check.json`. Для замера убери `--check` и выбери другое имя отчёта. Для сравнения сборок с нуля настрой две пустые папки с одинаковыми параметрами проекта. Обычная кнопка сборки в IDE не держит сессию открытой. Удобно запустить `edit` в терминале самой IDE, менять и сохранять файлы как обычно и нажимать Enter в этом терминале. [Примеры для пакета](../next/angles/#по-русски) · [Прототип на Ryzen и пакет на Core i3](../next/angles/RESULTS.md#по-русски)

**Сборка Debug.** С lab6 уже на первом шаге `edit` можно повторно использовать общий заголовок между разными файлами при обычном `-g` с DWARF 4 или 5. При `-g3` разбор хранится отдельно для каждого подходящего файла. Флаг `--overlap` разрешает ассемблеру начать работу, пока компилятор дописывает результат правки. Он действует после первого шага при `-j2` и выше, если на момент запуска свободен ещё один слот. Позже может прийти вторая задача. Расход процессорного времени и памяти может вырасти. Для проверки добавь `--overlap` в обе команды `edit` выше и задай новые имена отчётов.

JSON обновляется после каждого шага. `served` показывает число объектов, принятых от опытного компилятора. `reused` показывает, сколько из них собраны с уже готовым разбором. `direct` считает запросы, переданные обычному компилятору. На чистой сборке Debug возможен ноль в `served`. Попробуй ещё несколько правок. При `-j2` есть два места для разбора. Каждое может занимать сотни мегабайт. Команды с PCH, LTO и неподдерживаемыми параметрами выполняет исходный компилятор.

В пакет входит `igcc-lab-report`. Команда читает отчёты от lab2 до lab6. Чтобы прочитать отчёт lab6 на другом компьютере, скопируй `/usr/bin/igcc-lab-report` из этого пакета и выполни `python3 -I ./igcc-lab-report report.json --lang ru --details` с Python 3.11 или новее. [Старая версия скрипта](../next/tools/session_report.py) понимает отчёты до lab5 включительно.

~~~sh
igcc-lab-report out/session6.json --lang ru --details
igcc-lab-report out/check6.json --json > check-summary.json
~~~

Первая команда показывает время и причины передачи обычному компилятору по каждому шагу. В lab6 флаг `--details` добавляет пояснения частых причин на выбранном языке. При `--overlap` она также считает, сколько байтов ушло ассемблеру до сигнала о завершении компиляции. Чтобы узнать выигрыш по времени, сравни два запуска на одинаковых правках. В медиану попадают успешные шаги после первого, где хотя бы раз сработал лаунчер. Общая длительность учитывает все шаги и закрытие сессии, если оно записано. Запуск с `--check` включает повторную компиляцию для сверки. Для замеров проведи отдельную сессию.

- `initial build` означает, что отдельный файл при первой сборке ушёл обычному компилятору. При `edit limit` на этом шаге уже подготовлено предельное число новых состояний.
- При `unmatched` для команды не нашлось подходящей записи в плане. При `changed search` изменился поиск заголовков. При `diagnostic` компилятор выдал сообщение, которое стоит прочитать в терминале.
- `mismatch` означает расхождение с контрольной компиляцией. Останься на обычном компиляторе. В поле `different` видно, где разница — в объекте, зависимостях, коде выхода или диагностике.

Вторая команда оставляет только сводные цифры и причины. Идентификаторы запросов, контрольные суммы объектов и отпечатки ошибок туда не попадают. Скрипт ничего не отправляет. Перед публикацией посмотри, что вошло в сводку. Код выхода 1 означает расхождение или ошибку на последнем шаге, 2 — проблему с чтением отчёта.

Для разовой сборки Debug с нуля закрой сессию и выполни следующие команды в отдельной тестовой папке. Буква `q` завершит сессию после первой сборки. У отдельной команды `igcc-lab build` остались прежние правила группировки. Её можно попробовать на сборке с `-g0`.

~~~sh
cmake --build out/live6 --target clean -j2
printf 'q\n' | IGCC_CACHE=0 IGCC_PIPE=0 igcc-lab edit out/live6 -j2 --report out/cold5.json
~~~

**Для CLion, Qt Creator и VS Code** заведи отдельный профиль, комплект или пресет с такими же параметрами CMake. Интерактивную команду запускай в терминале на машине, где собирается проект. Обычная кнопка сборки IDE вне сеанса вызывает настроенный компилятор. Две сборки в одной папке одновременно не запускай. Для возврата выйди через **q** и выбери прежний профиль. Перед удалением пакета убери из настроек путь к `igcc-lab-launch` и заново настрой CMake в затронутых папках. Команда `sudo apt remove igcc-lab` удаляет дополнение.

Для сравнения создай вторую папку без `igcc-lab-launch`. Оставь те же флаги, линковщик, цели, число потоков и последовательность правок. Учитывай первый запуск при замере всей сессии. [Остальные флаги и ограничения](../next/debug/#по-русски) · [Замеры сборок и правок](../next/debug/RESULTS.md#по-русски)

### Как ускорить пересборку статических библиотек

На Debian 13 amd64 можно отдельно попробовать [igcc-archive ar1](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-ar1). Для начала возьми проект с GNU C++, Ninja и обычными статическими библиотеками без LTO. [Установка и откат](../next/experiments/archive_index/debian/#по-русски). Создай **новую** папку сборки. Добавь эти параметры при первой настройке CMake в терминале или в поле параметров CMake в CLion, Qt Creator или VS Code. Если проект уже задаёт `CMAKE_PROJECT_INCLUDE`, оставь его значение в покое.

~~~text
-DCMAKE_AR=/usr/bin/ar -DCMAKE_RANLIB=/usr/bin/ranlib -DCMAKE_PROJECT_INCLUDE=/usr/share/igcc-archive/igcc-archive.cmake
~~~

Проверь командой `ninja -C build-ar1 -t commands | grep 'igcc-archive/create'`, указав свою папку вместо `build-ar1`. Сравни время после одинаковых правок и запусти тесты. Дополнение работает только со статическими библиотеками. Следующий вариант с LLVM проверяй в отдельной папке.

Если после правки одного файла Ninja заново создаёт большую `.a`, проверь время работы `ar` и `ranlib`. На [16 правках sdktool с линковкой](../next/experiments/archives/#по-русски) переход на утилиты LLVM сократил всю серию **с 9,43 до 7,95 с**. Компилятор и линковщик оставались теми же. Все 17 версий библиотеки совпали побайтно. Эту настройку CMake можно применять независимо от igcc-lab.

На Debian 13 проверь `command -v llvm-ar-19 llvm-ranlib-19`. Если обе программы есть, добавь два параметра при **первой настройке новой папки сборки**. В IDE укажи их в поле параметров CMake. В терминале допиши их в конец команды настройки CMake вместе с остальными флагами.

~~~text
-DCMAKE_AR:FILEPATH=/usr/bin/llvm-ar-19 -DCMAKE_RANLIB:FILEPATH=/usr/bin/llvm-ranlib-19
~~~

В выводе `ninja -C out/live6 -t commands` найди строку с именем своей библиотеки. В старой папке команды могут по-прежнему вызывать GNU, даже если в кеше CMake уже указан LLVM. Проверь линковку, установку и тесты проекта. Замер сделан на обычных объектах ELF. Для GCC LTO оставь прежние совместимые утилиты до отдельной проверки. Для отката вернись к предыдущей папке сборки.

**Только для внутренних статических библиотек.** На [16 правок в Debug с lab4](../next/experiments/thin/#по-русски) ушло 13,32 с с обычными утилитами GNU, 10,59 с с LLVM и 10,17 с с LLVM в режиме `--thin`. Такой архив ссылается на исходные объектные файлы. Используй его, только если библиотека и её объекты всегда остаются в одной папке сборки. По ссылке есть пример для отдельной цели CMake. Для установки и распространения оставь обычный формат.

## Настройка CLion

1. Открой каталог с `CMakeLists.txt`. В **Settings → Build, Execution, Deployment → Toolchains** создай набор инструментов Linux или скопируй рабочий. Выбери машину с Debian, на которой собираешь. В **C Compiler** укажи `/usr/bin/igcc`, в **C++ Compiler** укажи `/usr/bin/ig++`. Оставь рабочий отладчик. Выбери CMake от 3.29 и Ninja.
2. Зайди в **Settings → Build, Execution, Deployment → CMake**. Добавь профиль `igcc` с этим набором, типом сборки `RelWithDebInfo`, Ninja и отдельной папкой `cmake-build-igcc`.
3. В **CMake options** впиши `-DCMAKE_LINKER_TYPE=MOLD -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON -DCMAKE_UNITY_BUILD=OFF`. Для сравнения без кеша в **Environment** самого профиля добавь `IGCC_CACHE=0`. Поле окружения в Run Configuration относится к запуску готовой программы.
4. Примени настройки и перезагрузи CMake. В переключателе Run/Debug выбери новый профиль и программу. В меню **Build** выбери сборку этой конфигурации. Для всего профиля есть **Build All in igcc**. Команда [Build Project может собрать сразу все профили](https://www.jetbrains.com/help/clion/build-actions.html). Проверь пути к компиляторам в выводе CMake. Если пользуешься готовым шаблоном, можно вызвать **Find Action → Load CMake Presets** и включить импортированный профиль в настройках CMake. Изначально он может быть выключен.

[Наборы инструментов JetBrains](https://www.jetbrains.com/help/clion/how-to-create-toolchain-in-clion.html) · [Профили](https://www.jetbrains.com/help/clion/cmake-profile.html) · [Пресеты](https://www.jetbrains.com/help/clion/cmake-presets.html)

## Настройка Qt Creator

1. **Кит** объединяет компиляторы, версию Qt, отладчик и устройство сборки. В **Preferences → Kits → Compilers** добавь или скопируй две записи GCC для C и C++. Укажи `/usr/bin/igcc` и `/usr/bin/ig++` соответственно, дай им понятные имена.
2. В **Preferences → Kits** скопируй рабочий Desktop-кит со своей версией Qt. Выбери новые компиляторы. Сохрани устройство, ABI, версию Qt и отладчик. Назови копию `Desktop igcc`.
3. В **Projects → Build & Run** активируй этот кит. Открой **Build** и задай новый каталог сборки, например `build-qt-igcc`. В **Initial Configuration** проверь `CMAKE_C_COMPILER` и `CMAKE_CXX_COMPILER`. Отдельными строками добавь `CMAKE_LINKER_TYPE=MOLD`, `CMAKE_DISABLE_PRECOMPILE_HEADERS=ON` и `CMAKE_UNITY_BUILD=OFF`. Для сравнения без кеша в **окружении сборки** укажи `IGCC_CACHE=0`.
4. Запусти CMake. Если нужна одна программа, выбери её в [Build Steps](https://doc.qt.io/qtcreator/creator-build-settings-cmake.html#cmake-build-steps). Собери проект и посмотри **Compile Output**. Если остался старый компилятор, укажи другой пустой каталог сборки. Для шаблона с пресетами есть **Build → Reload CMake Presets**.

Если проект ещё на qmake, создай отдельный каталог рядом с `app.pro`. В нём выполни `qmake6 ../app.pro QMAKE_CC=/usr/bin/igcc QMAKE_CXX=/usr/bin/ig++ QMAKE_LINK=/usr/bin/ig++`, затем `make -j4`. Подставь имя своего проекта и команду qmake для своей версии Qt. Для динамической библиотеки добавь `QMAKE_LINK_SHLIB=/usr/bin/ig++`. Инструменты Qt вроде `moc` и `rcc` по-прежнему генерируют код и ресурсы.

[Переменные qmake](https://doc.qt.io/qt-6/qmake-variable-reference.html) · [Компиляторы в Qt Creator](https://doc.qt.io/qtcreator/creator-tool-chains.html) · [Киты](https://doc.qt.io/qtcreator/creator-targets.html) · [Пресеты CMake](https://doc.qt.io/qtcreator/creator-build-settings-cmake-presets.html)

## Настройка VS Code

1. Установи расширения Microsoft **CMake Tools** и **C/C++** в окружении сборки. При удалённой работе открой на Debian папку с `CMakeLists.txt`.
2. Положи в неё файл пресетов, как в разделе про CMake. В настройках рабочей области выставь `cmake.useCMakePresets` в `always`. Тогда сработает и вариант с одним `CMakeUserPresets.json`.
3. Нажми `Ctrl+Shift+P`. По очереди выбери **CMake: Select Configure Preset** → `igcc-dev`, **CMake: Configure**, **CMake: Select Build Preset** → `igcc-dev` и **CMake: Build**.
4. Для сборки одной программы используй [CMake: Build Target](https://github.com/microsoft/vscode-cmake-tools/blob/main/docs/build.md#build-a-single-target). Проверь вывод CMake и выполни `ctest --preset igcc-dev` во встроенном терминале. Поле `compilerPath` в `c_cpp_properties.json` настраивает подсказки IntelliSense. Компилятор при сборке выбирает пресет CMake.

[Инструкция Microsoft по пресетам](https://github.com/microsoft/vscode-cmake-tools/blob/main/docs/cmake-presets.md)

## Флаги и переменные

**Куда что писать?** В `IGCC_CACHE=0 cmake --build out/manual -j4` первая часть задаёт переменную окружения на время сборки. В `cmake -S . -B out/manual -DCMAKE_BUILD_TYPE=Debug` параметр `-D` задаёт настройку CMake. В команде `ig++ -DDEBUG=1` он определяет макрос в коде. Если написать `-DIGCC_CACHE=0` в настройках CMake, драйвер igcc об этом не узнает.

| Переменная окружения | Что делает |
|---|---|
| `IGCC_TRACE=1` | Печатает в поток ошибок решения драйвера на каждом вызове. Обычно выключена. |
| `IGCC_CACHE=auto` | Подключает ccache к подходящим командам `-c -MD`. При `1` пробует и другие подходящие компиляции. При `0` сам igcc кеш не запускает. Внешний кеш проекта может остаться. |
| `IGCC_CACHE=adaptive` | Включён по умолчанию в [igcc-edits](../next/experiments/editcache/#по-русски) начиная с edits2. Если исходник новее объекта, используется режим зависимостей. Для остальных подходящих команд с `-MD` разрешена дополнительная проверка препроцессором. Одних дат для возврата файла недостаточно. |
| `IGCC_CACHE=preprocess` | В [драйвере для пересборок](../next/experiments/editcache/#по-русски) и новой сборке из исходников разрешает ccache проверить результат препроцессора после прямого промаха на подходящих командах `-c -MD`. В старом драйвере 0.5.0 exp2 этого значения нет. |
| `IGCC_PIPE=auto` | При обычной сборке с отладочной информацией передаёт ассемблерный текст по каналу без промежуточного файла. При `1` пробует это и без отладочной информации. При `0` перестаёт добавлять `-pipe`. |
| `IGCC_LD=auto` | Как и `system`, сохраняет линковщик GCC. Можно выбрать установленный `mold`, `bfd`, `gold` или `lld`. Явный выбор проекта главнее. |
| `IGCC_DISABLE=1` | Передаёт вызов системному GCC. Версия GCC при этом может измениться. |
| `IGCC_GCC=16` | По умолчанию используется ускоренный GCC 16. Значения `13`, `14`, `15` и `system` выбирают соответствующий внешний компилятор. |
| `IGCC_COMPAT_BIN` | Абсолютный путь к каталогу с выбранными `gcc-N` и `g++-N`. По умолчанию `/usr/bin`. |

Пресеты сами задают окружение и указывают mold явно. Меняй их настройки в локальном JSON. Для сравнения со штатным линковщиком убери `CMAKE_LINKER_TYPE` в своей копии шаблона и создай новые каталоги сборки. Если проект уже запускает ccache сам, задай `IGCC_CACHE=0`. Сравни вывод `ccache -s` до и после сборки, чтобы увидеть попадания в кеш. В общей статистике могут быть другие проекты.

В примере после сборки `igcc-check` проверь выбор компилятора и отдельно скомпилируй один файл с трассировкой.

~~~sh
grep -E '^CMAKE_(C|CXX)_COMPILER:' out/igcc-check/CMakeCache.txt
IGCC_TRACE=1 IGCC_CACHE=0 ig++ -g -c main.cpp -o out/igcc-check/probe.o
~~~

Ищи `frontend=/usr/lib/igcc/toolchains/16 cache=off pipe=added linker=none`. Если аргументы переданы в файле или используются особые настройки GCC, драйвер может отключить автоматические опции. При `frontend=system` работает отдельный компилятор.

### Как выбрать версию C++ или GCC

По умолчанию у GCC 16 включён GNU C++20. С флагом `-std=c++17` тот же компилятор применяет правила C++17. Если нужен сам GCC 13, запускай `ig++-13` или `igcc-13`. Номер в имени программы главнее `IGCC_GCC`. Старый компилятор должен быть установлен, иначе увидишь сообщение и код 127. У него свои заголовки и настройки. Ускорения этого выпуска относятся к GCC 16.

~~~sh
ig++ -std=c++17 -fsyntax-only main.cpp
ig++-13 -dumpfullversion
IGCC_GCC=14 ig++ -dumpfullversion
~~~

Можно распаковать пакеты Debian в свой каталог. Выполни команды ниже в корне репозитория igcc. [Загрузчик](../next/tools/extract.py) проверит контрольные суммы. Каталог назначения должен быть новым. При настройке и сборке проекта задай один и тот же `IGCC_COMPAT_BIN`. GCC 14 обычно есть в Debian 13. Для GCC 13 укажи CMake `CC=igcc-13 CXX=ig++-13` и создай чистый каталог сборки. При смене компилятора пересобери модули, объекты LTO, PCH и плагины.

~~~sh
python3 next/tools/extract.py --compat 13 15 --into "$HOME/igcc-compat"
IGCC_COMPAT_BIN="$HOME/igcc-compat/old13/usr/bin" ig++-13 -dumpfullversion
IGCC_COMPAT_BIN="$HOME/igcc-compat/old15/usr/bin" ig++-15 -dumpfullversion
~~~

| Флаг компилятора | Для чего |
|---|---|
| `-std=c++20`, `-Wall -Wextra` | Выбрать стандарт языка и включить распространённые предупреждения. |
| `-O0`, `-Og`, `-O2`, `-O3` | От минимума оптимизаций через режим для отладки к более сильной оптимизации. Компиляция может стать дольше. Реальные флаги проверь в `compile_commands.json`. |
| `-g`, `-g0` | Добавить или убрать отладочную информацию. Debug, Release и RelWithDebInfo — конфигурации CMake. Проект может переопределять их флаги. |
| `-Iinc`, `-DNAME=1` | Искать заголовки в `inc` и определить макрос. |
| `-Llib`, `-lfoo`, `-fuse-ld=mold` | Искать библиотеки в `lib`, подключить `foo` и выбрать mold. Библиотеки указывай после объектов, которые их используют. |
| `-MD`, `-MMD` | Записать зависимости от заголовков, чтобы система сборки знала, что пересобрать. `-MMD` пропускает системные заголовки. Обычно за это отвечают CMake и Ninja. |

В CMake настраивай конкретную цель через `target_compile_features`, `target_compile_options`, `target_compile_definitions`, `target_include_directories` и `target_link_libraries`. Ради самого перехода на igcc переписывать `CMakeLists.txt` не нужно. [Флаги GCC](https://gcc.gnu.org/onlinedocs/gcc-14.2.0/gcc/Option-Summary.html) · [Цели CMake](https://cmake.org/cmake/help/v3.31/manual/cmake-buildsystem.7.html)

## Замеры и графики

**Что тормозит пересборку?** [Замерь один запуск Ninja](../next/results/ninja/#по-русски) двумя командами до и после привычной сборки. Увидишь, сколько времени компиляция и создание статических библиотек шли отдельно и сколько параллельно. В сводке JSON нет путей к проекту и командных строк.

**Один замер вручную.** Ниже используем уже настроенный `out/manual`. Для пересборки сначала поправь исходник. Для чистой сборки настрой новый пустой каталог и измерь первый запуск. Журналы складываем отдельно от исходников.

~~~sh
logs=$(mktemp -d)
echo "$logs"
date -Is >"$logs/date.txt"
git rev-parse HEAD >"$logs/revision.txt"
IGCC_CACHE=0 /usr/bin/time -f 'wall=%e s  max_rss=%M KiB  status=%x' \
  -o "$logs/time.txt" cmake --build out/manual -j4 --verbose >"$logs/build.log" 2>&1
cat "$logs/time.txt"
igcc-run ctest --test-dir out/manual --output-on-failure
~~~

`wall` — сколько секунд ты ждал. `max_rss` — пик памяти одного процесса, по нему нельзя судить о суммарном расходе всей параллельной сборки. Проверь `status=0` и результат тестов. Вне репозитория пропусти строку с Git. Отдельно запиши незакоммиченные правки, процессор, версии компиляторов, цель, число задач и флаги. Для долгого хранения скопируй результаты из временного каталога. В выводе команд и ошибок бывают закрытые данные.

**Сравнение на своём проекте.** Дополнительный пакет [igcc-pilot](../pilot/README.md) ведёт два независимых дерева CMake/Ninja. Проверь, что хватит места для обоих. Установи его один раз на той же машине, где собираешь.

~~~sh
(
  cd "$HOME/Downloads" &&
  sha256sum -c igcc-pilot_0.2.0_all.deb.sha256 &&
  sudo apt install ./igcc-pilot_0.2.0_all.deb
)
control="$HOME/igcc-control"
python3 "$IGCC_REPO/next/tools/extract.py" --only-gcc16 --into "$control"
if [ -d "$control/binutils" ]; then
  export LD_LIBRARY_PATH="$control/binutils/usr/lib/aarch64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
~~~

Открой `examples/first-build` или корень своего проекта. Выбери ещё не существующий каталог вне исходников. Уже на шаге `init` будут выполнены две пары чистых сборок с чередованием порядка. Если одну сборку ты обычно ждёшь час, здесь их будет **четыре**. Начни с маленького примера.

~~~sh
trial="$HOME/igcc-first-01"
igcc-run igcc-pilot init . "$trial" --gcc-bin "$control/new16/usr/bin" --config RelWithDebInfo -j4 --rounds 2 --no-cache --test --exclude out
~~~

Теперь поменяй только приветствие в `main.cpp` и сохрани. После каждой новой правки запускай следующие команды. Пока обе сборки идут, исходники больше не трогай.

~~~sh
igcc-run igcc-pilot run "$trial"
igcc-pilot report "$trial"
python3 "$IGCC_REPO/tools/igcc_bars.py" "$trial/share.json" "$trial/times.svg" --lang ru
~~~

Открой `times.svg` браузером. Чем короче полоска, тем быстрее. У каждой группы своя шкала. Процент показывает изменение времени относительно GCC. Если вместо 10 с ты ждал 8 с, увидишь −20%. Плюс означает, что сборка заняла больше времени. На [данных маленького примера](results/first-build/share.json) видно, как выглядит отчёт. На таком масштабе случайные колебания времени велики.

![Полоски времени GCC и igcc для двух пар чистых сборок и одной правки](results/first-build/times-ru.svg)

- **С нуля** сравниваем медианы. Для **новых правок** сравниваем суммарное время ранее не встречавшихся изменений. Делим время GCC на время igcc. Если было 12 секунд, а стало 9, ускорение составило 1,33 раза, экономия времени 25%.
- Повтор команды без правки даст пустой запуск. Возврат к уже собранной версии может дать попадание в кеш. В график они не попадают. Отдельно попробуй `.cpp`, приватный заголовок и заголовок с множеством включений. Тип заголовка можно отметить через `igcc-run igcc-pilot run "$trial" --kind private` или `--kind public`.
- В замер входят Ninja, генераторы и линковка. Первичная настройка и CTest идут отдельно. Оставь те же машину, параметры проекта, линковщик и число задач. Пилот отключает PCH и по умолчанию unity. `--no-cache` отключает оба кеша. Для кеша у обоих замени его на `--gcc-cache`. Без этих двух параметров ccache включён только у igcc. Для других условий заведи новый каталог испытания.
- Убери `--test`, если тесты не зарегистрированы. `--target MyApp` выбирает одну цель, `--linker system` оставляет выбор линковщика за GCC. Повторяй `-D` для настроек проекта. `--exclude out` пропускает старые сборки при поиске изменений в исходниках. Исключай только каталоги, которые не участвуют в сборке как входные данные.
- Если `run` упал, посмотри `logs/`, устрани причину, затем выполни `igcc-run igcc-pilot run "$trial" --sync`. Обе сборки вернутся к одним исходникам вне зачёта. После ошибки `init` начни заново в другом каталоге. Перед передачей проверь `share.json`. Файл `private.json`, код, кеши и журналы оставь у себя. Автоматической отправки нет.

## Ошибки и откат

**Собирает старым компилятором или время не изменилось.** Проверь пути, `IGCC_TRACE=1` и реальные команды с `--verbose`. Посмотри, было ли Ninja что собирать. Убедись, что переменные заданы в окружении сборки IDE. Если есть ошибка, повтори упавшую команду с `IGCC_DISABLE=1`. После успешной сборки запусти программу и тесты.

**Локальный журнал по желанию.** В [инструкции igcc-log](../feedback/README.md) есть установка отдельного пакета `igcc-log_0.3.1_amd64.deb` или версии для `arm64` и способ запуска без установки. Если пакет установлен, для диагностики создай отдельный профиль с такими параметрами. Замеры скорости проводи без журнала.

~~~sh
CC=/usr/bin/igcc CXX=/usr/bin/ig++ cmake -S . -B out/diagnostics -G Ninja \
  -DCMAKE_C_COMPILER_LAUNCHER=/usr/bin/igcc-log \
  -DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/igcc-log
cmake --build out/diagnostics -j4
igcc-log --summary
~~~

По умолчанию ошибки сохраняются в `$XDG_STATE_HOME/igcc/events` или `~/.local/state/igcc/events`. Чтобы задать своё место, укажи один и тот же абсолютный путь в `IGCC_LOG_DIR` при сборке и при чтении сводки. `IGCC_LOG_WARNINGS=1` добавляет предупреждения. С `IGCC_LOG_DETAIL=1` в журнал могут попасть имена, пути и фрагменты кода. Проверь содержимое перед отправкой.

**Вернуться на GCC.** Выбери старый профиль или настрой и собери `gcc-check`. Если ставил дополнительные пакеты, удали установленные через `sudo apt remove igcc-pilot igcc-log`, затем сам компилятор через `sudo apt remove igcc`. Сохрани нужные результаты. После этого можно убрать созданные тобой каталоги сборок и испытаний.

[К проекту](../README.md#по-русски)
