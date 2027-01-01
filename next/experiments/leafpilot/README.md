# Test a private GCC 16.2 C++ frontend

**CMake detected GNU 16.2.0 through both `ig++` and `g++`.** The native
Linux pilot matched the control in 48 compiled and linked cases, 32 IDE
diagnostic cases and two threaded CMake tests. The first class-lookup
change alone made no measurable difference to a 47-object Qt target.
[По-русски](#по-русски)

**For a ready-made C++ compiler**, use the [pilot3 add-on](addon/) with igcc 0.5.0 exp2. Select `/usr/lib/igcc-leafpilot/bin/ig++` as the C++ compiler in a new CMake build. [Measurements](results/) include both memory use on large C++ files and timings with linking.

Select a prepared kit in a separate build directory. The existing igcc exp2
driver, C compiler, standard headers, libraries, assembler and linker stay
in place. Only C++ compilation uses the selected private `cc1plus`.

```sh
cxx="$kit/leaf/bin/ig++"
"$cxx" -print-prog-name=cc1plus
cmake -G Ninja -S "$project" -B "$build" \
  -DCMAKE_CXX_COMPILER="$cxx" -DCMAKE_CXX_COMPILER_LAUNCHER= \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON
cmake --build "$build" --parallel 2
ctest --test-dir "$build" --output-on-failure
```

Use absolute paths and a test project that respects the CMake settings.
The command from `-print-prog-name` should be inside `$kit/leaf/libexec`.
The candidate slot retains the name `leaf` for every recipe. In an IDE,
select the same absolute `ig++` path as the C++ compiler and create a
fresh build profile. To undo the trial, remove the separate build and kit
directories. The [optional local package](addon/) supports extraction
without installation. A separate [source recipe](addon/SOURCE.md) keeps
the compiler sources, profiles and rebuild steps together.

## What the tools compare

| Recipe | Control | Candidate |
| --- | --- | --- |
| `leaf` | Recompiled original `name-lookup.cc` | [Early return](guard.inc) for a missing name in the current class |
| `foldreuse` | Recompiled original `cp-gimplify.cc` | [Bounded lookup tables](../foldreuse/) in lean mode |
| `combined` | Both original objects | Both changes, preserving link and checksum order |
| `defer` (pilot3) | Lean folding | Lean folding with [memory-aware collection](../heap/defer/) |

The [generator](generate.py) checks the pristine GCC 16.2 source hash and
pins both the clean patch and the generated translation unit. Its output
matches [the original experiment](../earlytypes/) byte for byte. The guard
runs only for the innermost incomplete main class variant with matching
base information, no base classes and modules disabled. Conversion names,
possible matches and anonymous aggregates keep the original lookup.
Nothing is remembered across declarations. The [independent witness and
recovery tests](../earlyaudit/) exercise this decision separately.

The [smoke test](smoke.py) uses ISO and GNU dialects for C++98, 03, 11,
14, 17, 20, 23 and 26. It checks a response file and a source name
containing a space at `-O0 -g`, `-O2` and `-O2 -g`. The preprocessed source,
assembly, ELF object, dependency file and executable must match. Both
executables run. Parseable repairs must match byte for byte. The SARIF
check excludes invocation arguments and timestamps and verifies repair
coordinates and a subsequent error. A CMake project tests a private
implementation header, an unchanged consumer, a thread and a no-op build.

The [Qt runner](qt.py) uses 46 Unix sources from Qt Creator 16.0.1
QmlPuppetCommunication plus one generated MOC translation unit. The timer
covers a clean Ninja build of all 47 objects, the static archive and an
executable linked with mold. Configuring CMake, compiling the fixed
consumer, comparing outputs, checking the dependency graph and running
the executable are outside the timer. There is no compiler launcher, PCH
or object reuse. All object and dependency files, archive members, archive
bytes and executable bytes must match at the same paths. A subsequent
build must be a no-op. This target is a small subset of Qt Creator.

In the native `leaf` test, two pairs in opposite orders at `-j6 -O0 -g`
took about **11.84 s** per side. Median control/candidate ratios were
**0.999986** for elapsed time and **1.001661** for CPU time. The control
was a matched rebuild. Both sides used the same PGO and ThinLTO settings.
Ratios above one favor the candidate. Tiny differences between separately
linked compilers can reflect layout and run-to-run noise.

For `foldreuse` before BOLT, the choice of control changed the conclusion.
With the same 47 objects at `-O0 -g -j6` the candidate saved about 1.50%
of elapsed time against its matched rebuild. It took 1.49% longer than
the released compiler. These are small samples.

| Control / candidate, two pairs | Wall ratio | CPU ratio |
| --- | ---: | ---: |
| Matched base / foldreuse | 1.015232 | 1.016551 |
| Installed exp2 / foldreuse | 0.985344 | 0.984702 |
| Matched base / foldreuse, both trained with BOLT | 1.014667 | 1.014002 |
| Installed exp2 / foldreuse trained with BOLT | 1.008943 | 1.008623 |

The first release comparison ran exp2 in 11.5153 s and the candidate
in 11.6881 s. Reversing the order gave 11.6963 s for the candidate
and 11.5264 s for exp2. This comparison includes release layout and
driver differences. The first extracted add-on also passed the same
16-dialect, 48-program, 32-diagnostic and two-project smoke test.

After per-image BOLT training, exp2 and the candidate took 11.5450 s and
11.4466 s in the first pair. Reversing the order gave 11.4326 s and
11.5388 s. The matched pair took 11.5972 s and 11.4347 s, then 11.4432 s
and 11.6163 s. That puts the candidate about 0.89% ahead of the release
on this target. Two pairs cannot establish a general performance gain.

## Reproduce on Debian amd64

Use the private [GCC 16.2 build tree](../../BUILD.md) with `src-igcc`,
`native/optimized/gcc`, `native/compiler.profdata`, Clang and LLD 19 and
the installed igcc `0.5.0~exp2`. Work as an ordinary user. Each destination
must be new. Use absolute, whitespace-free paths. From this directory,
choose **one** pair of builds.

```sh
# Class lookup
bash build "$work" "$run/base" base
bash build "$work" "$run/trial" leaf
variant=leaf

# Folding
bash ../foldreuse/build "$work" "$run/base" base
bash ../foldreuse/build "$work" "$run/trial" lean
variant=foldreuse

# Both
bash pair/build "$work" "$run/base" base
bash pair/build "$work" "$run/trial" combined
variant=combined

# Identical folding, ordinary and deferred collection
bash ../heap/defer/build "$work" "$run/base" base
bash ../heap/defer/build "$work" "$run/trial" trial
variant=defer
```

[Staging](stage.py) checks the manifests, selected sources, common
profile, target, compiler version and private frontend paths. It rejects
known experiment selectors and diagnostic probes. A dedicated `-B`
directory contains only the frontend. Both names forward the original
arguments. Keep the entire prefix together. The optional BOLT step uses
LLVM 19 and a separate destination. With `--train`, use the original exp2
profile, an extracted JsonCpp 1.9.6 tree and [standard.cc](../../tools/standard.cc).
Each binary gets a separate four-object training run checked against the
installed compiler. Without `--train` both sides reuse the supplied profile.

```sh
kit="$run/kit"
python3 -B stage.py "$work" "$run/base" "$run/trial" "$kit" --variant "$variant"
python3 -B bolt.py "$kit" "$profile" "$run/kit-bolt" --train "$jsoncpp"
```

Use the chosen `kit` for the following tests. For the BOLT variant set
`kit="$run/kit-bolt"` first. The [Qt fixture](../regions/featureninja/)
needs the original source tree, the extracted Qt 6.8.2 private header root
and a matching MOC directory. The second invocation uses the installed
exp2 `g++` directly, with no added `-B`. It verifies the release driver
and frontend hashes. On an object or dependency mismatch the runner
retries that input with the installed compiler, the same compiler through
a fresh `-B` and both private images, then rejects the run.

```sh
python3 -B qt.py "$kit" "$source" "$private" "$autogen" "$run/matched" --jobs 6 --pairs 2
python3 -B qt.py "$kit" "$source" "$private" "$autogen" "$run/release" --jobs 6 --pairs 2 --installed
python3 -B smoke.py "$kit" "$run/smoke"
GCC16_SOURCE="$work/src-igcc" python3 -B -Werror test_leafpilot.py
```

Use `--opt 2` to test `-O2 -g` on the Qt target. The [startup study](init/)
has a separate experimental backend and a separate measurement protocol.

## По-русски

Если у тебя установлен igcc 0.5.0 exp2, возьми [дополнение pilot3](addon/) и выбери `/usr/lib/igcc-leafpilot/bin/ig++` в новом профиле CMake. Вариант `defer` проверяет доступную память перед очисткой внутренних объектов GCC. [Результаты](results/#по-русски) включают сравнение с установленным компилятором и замеры с линковкой.

В отдельном профиле CMake укажи полный путь к `$kit/leaf/bin/ig++` или
`$kit/leaf/bin/g++`. Проверить выбор фронтенда можно командой
`"$kit/leaf/bin/ig++" -print-prog-name=cc1plus`. Самостоятельный запуск
показан в первом блоке. Старый каталог сборки оставь как есть. В качестве
контроля используй `$kit/base/bin/ig++`. Чтобы убрать эксперимент, достаточно
удалить его отдельный каталог сборки и комплект. Есть и [вариант с deb](addon/).

В исходном опыте с поиском имён CMake увидел GNU 16.2.0. Для 16 режимов
языка, от C++98 до C++26 с вариантами GNU, прошли 48 сборок с запуском
и 32 проверки диагностики. Сверили подсказки исправлений и координаты
ошибок в SARIF. Отдельно проверили две сборки CMake с потоком, Pimpl,
изменением приватного заголовка и повторным запуском без изменений.

На 47 объектах небольшого компонента Qt Creator сам по себе ранний выход
из поиска имён дал примерно те же 11,84 секунды при `-j6 -O0 -g`.
Измеряли чистую сборку без PCH и кеша объектов, включая архив и линковку.
Контрольную и изменённую версии пересобрали одинаковыми флагами. Сравнение
с установленным exp2 запускается отдельно через `--installed`. Во всех
отчётах отношение больше единицы означает выигрыш кандидата.

Рецепт `leaf` меняет поиск имён в классе, `foldreuse` ускоряет повторный
поиск при свёртке выражений, `combined` объединяет оба объекта. Название
папки кандидата всегда `leaf`. Выбранный рецепт записывается в отчёт.
Для дополнительной оптимизации размещения кода BOLT создаёт ещё одну пару
в отдельной папке. Флаг `--train` включает обучение для каждого образа.
Все команды рассчитаны на изолированный Debian amd64 с установленным igcc
и заранее подготовленным деревом сборки GCC 16.2.

Для `foldreuse` до BOLT сравнение с одинаково собранной базой показало
сокращение времени примерно на 1,50%. С установленным exp2 результат
обратный, кандидат потратил на 1,49% больше времени. Проверили две пары
в разном порядке. Первый распакованный пакет прошёл те же функциональные
проверки. [Отдельный рецепт](addon/SOURCE.md) описывает подготовку архива
с полными исходниками и профилями.

После раздельного обучения BOLT для двух образов кандидат на этом же
тесте сократил время примерно на 1,45% относительно такой же сборки без
изменения алгоритма и на 0,89% относительно установленного exp2.
Проверили по две пары в каждом сравнении. Для уверенного вывода по
другим проектам данных пока мало.
