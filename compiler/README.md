# Read and build the modified GCC sources

**Open the actual C++ files used to build `cc1plus`.** Start with the [x86 text scanner](exp2/libcpp/lex.cc#L274), the [C++ type check](exp2/gcc/cp/decl2.cc#L3184) or the [header guard switch](lab5/libcpp/lex.cc#L4164). Each table below also links to a short diff. [По-русски](#по-русски)

```text
ig++       src/igcc.c → GNU g++ driver → cc1plus → assembler → linker
lab edit   session manager → eligible work in lab5 or lab6 cc1plus
                           → ordinary ig++ for other work
```

The [command launcher](../src/igcc.c#L207) and [its native tool selection](../src/native.h) use C. The compiler is a modified **GNU GCC 16.2.0**. We keep the changed translation units here with their original context, including the parts written by GCC contributors. There are 15 distinct paths and three revisions of `libcpp/lex.cc`. Most lines in these files come from GCC. Of 111,422 lines across the 17 source files, the patch series account for **+352 / −12 lines for exp2**, **+1,547 / −19 more for lab5** and **+36 / −0 for lab6**, including comments and blank lines. The three versions of the scanner are counted separately. Recalculate the changes with `git apply --numstat next/patches/*.patch`, `git apply --numstat compiler/changes/*.patch` and `git apply --numstat compiler/lab6/lex.patch`.

## exp2 · ordinary ig++

| C++ source | What changed | Diff |
|---|---|---|
| [libcpp/lex.cc](exp2/libcpp/lex.cc#L274) | Look for special bytes with SSE2 or AVX2 selected on the host | [scanner](../next/patches/amd64-scan.patch) |
| [gcc/cp/decl2.cc](exp2/gcc/cp/decl2.cc#L3184) | Determine visibility for common simple types before the general traversal | [types](../next/patches/visibility.patch) |
| [gcc/config/i386/i386-options.cc](exp2/gcc/config/i386/i386-options.cc#L1545) | Reuse validation of identical target settings in a narrow case | [x86 options](../next/patches/amd64-options.patch) |
| [gcc/ggc-common.cc](exp2/gcc/ggc-common.cc#L1091) | Account for memory limits when sizing the GCC heap | [memory](../next/patches/memory.patch) |
| [gcc/ggc-page.cc](exp2/gcc/ggc-page.cc#L526) | Return large pages under the selected policy | [memory](../next/patches/memory.patch) |
| [gcc/diagnostics/file-cache.cc](exp2/gcc/diagnostics/file-cache.cc#L724) | Handle a line break across a buffer refill | [diagnostics](../next/patches/refill.patch) |
| [gcc/c-family/c-pch.cc](exp2/gcc/c-family/c-pch.cc#L421) | Close the PCH descriptor once | [ownership](../next/patches/pch-close.patch) |

## lab5 · additional C++ changes for edit sessions

These nine files are applied **on top of exp2** on amd64. The parser is large. Its [short diff](changes/parser.patch) also works when GitHub limits the file preview.

| C++ source | What changed | Diff |
|---|---|---|
| [gcc/cp/parser.cc](lab5/gcc/cp/parser.cc#L811) | Keep a parser alive and resume parsing eligible inputs | [parser](changes/parser.patch) |
| [libcpp/lex.cc](lab5/libcpp/lex.cc#L4125) | Check where to pause, switch guards, recognize generated QML prefixes | [lexer](changes/lex.patch) |
| [libcpp/files.cc](lab5/libcpp/files.cc#L213) | Track included files, search paths and file identity | [files](changes/files.patch) |
| [gcc/incpath.cc](lab5/gcc/incpath.cc#L261) | Watch directories used for include searches | [directories](changes/incpath.patch) |
| [libcpp/macro.cc](lab5/libcpp/macro.cc#L562) | Fall back for time-dependent macros | [macros](changes/macro.patch) |
| [libcpp/directives.cc](lab5/libcpp/directives.cc#L3386) | Check conditional state before changing guards | [directives](changes/directives.patch) |
| [libcpp/symtab.cc](lab5/libcpp/symtab.cc#L98) | Detect use of a guard name | [symbols](changes/symtab.patch) |
| [libcpp/mkdeps.cc](lab5/libcpp/mkdeps.cc#L728) | Update dependencies for the current input | [dependencies](changes/mkdeps.patch) |
| [gcc/cp/cp-gimplify.cc](lab5/gcc/cp/cp-gimplify.cc#L85) | Skip selected leaves that cannot change in this traversal | [tree walk](changes/cp-gimplify.patch) |

[The client](../next/launch/client.c) uses C. Python coordinates [sessions](../next/debug/runtime/), applies the historical source transformations in the release recipe, and runs many experiments and checks. A language bar counts tracked text. It cannot tell which program compiled your C++ or how much time each component used.

## lab6 · shared Qt headers

**[Read the entire lab6 lexer](lab6/libcpp/lex.cc#L4099)** or [compare the change to lab5](lab6/lex.patch). The native code recognizes a literal `#include <QMetaType>` after `#pragma once` in a file's own header. The [planner](../next/angles/assemble_lab.py) enables new groups only with `--angles`. The other eight C++ units in the lab5 table are unchanged.

To edit C++ directly, start with the prepared `../igcc-work` tree described below. The first check compares the release recipe, input hashes and diff. After editing `lab6/libcpp/lex.cc`, stage the local files in a new directory and build. The shared makefile still uses the name `lab5` inside that temporary directory. The tree in this repository stays in place.

~~~sh
python3 -B compiler/lab6/source.py
python3 -B compiler/lab6/source.py --stage ../lab6-src
JOBS=2 bash ../lab6-src/compiler/compile ../igcc-work ../lab6-trial
~~~

To reproduce the published build with its layout profile, use the [lab6 source archive and rebuild instructions](../next/angles/) instead. The comparison script in this checkout verifies that both routes compile the same C++ files.

### Experimental fix outside the package

A nested C++20 requirement inside a parameter pack can crash GCC 16.2. [Read the C++ patch](../next/experiments/packcheck/constraint.patch), [see a small reproducer and workaround](../next/experiments/packcheck/) or compare the 90 targeted commands. This separate experiment changes the keys used to cache constraint checks. The release files above remain unchanged.

## Get the whole tree

Use Linux with a case-sensitive filesystem. From this repository root, use the [lab6 source release](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab6) or the [GNU mirror](https://gcc.gnu.org/pub/gcc/releases/gcc-16.2.0/gcc-16.2.0.tar.xz). The self-contained release asset ends in `_source.tar.xz`. GitHub's automatic ZIP contains this checkout only. The unpacker verifies the release file and the GNU archive before extraction. It also accepts a standalone GNU tarball. Use a new output directory.

```sh
bash compiler/check
bash compiler/unpack lab6 igcc-lab_0.5.1.lab6_amd64_source.tar.xz gcc-with-igcc
```

The first argument selects the source files from your checkout. `exp2` applies the seven ordinary changes, `lab5` adds the earlier session changes and `lab6` also switches the lexer. All three can use either verified release archive. The merged tree is for browsing and editing. To build the distributable package, follow [the lab6 recipe](../next/angles/rebuild) in the extracted bundle.

## Compile the checked-in C++ directly

On Debian 13 amd64 with [build dependencies](../next/BUILD.md) and [exp2](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2) installed, extract the lab6 or lab5 source asset alongside the checkout. Use an unprivileged account, paths without spaces and fresh output directories. The first step builds the base using the supplied profile. With an existing prepared base, start at the second step. Both default to two jobs. Set `JOBS` to a number from 1 through 12 to control concurrency.

```sh
bash compiler/prepare ../igcc-lab_0.5.1.lab6_amd64_source ../igcc-work
bash compiler/compile ../igcc-work ../igcc-trial
bash compiler/smoke /usr/lib/igcc/toolchains/16/bin/g++ ../igcc-trial/cxx
../igcc-trial/cxx -print-prog-name=cc1plus
```

These commands build lab5. For lab6, run `prepare` and then [the three lab6 commands](#lab6--shared-qt-headers). Edit the files under `compiler/lab5/` and rerun `compile` with a new output directory. Changes in `exp2/` need a fresh `prepare`. This development build uses the [native Make rules](native.mk) directly. It skips the intermediate compiler links and final BOLT layout. It does not install anything. The [smoke test](smoke) compares ordinary compiler outputs and diagnostics. [Session tests](../next/headers/RESULTS.md) run separately. If you change the native files, update the corresponding release recipe and tests before shipping.

### What we verified on Debian 13 amd64

Both staged builds matched these 16 C++ inputs byte for byte. We also unpacked the full release with `compiler/unpack`, used a prepared exp2 base and linked `cc1plus` from [the native sources](native.mk). The direct development binary differs from the staged binary even before BOLT. In [the smoke test](smoke) it matched the regular exp2 compiler in **56 of 56 pairs** across 28 ISO and GNU spellings of C++98 through C++26. One small valid program and one expected error per dialect checked exit status, output, diagnostics and any object and dependency files. This test runs without a persistent session. See the [independent package rebuild](../next/headers/RESULTS.md#what-we-verified) for the separate byte-level check of the release.

## По-русски

**Здесь можно открыть готовые исходники C++, из которых собирается наш `cc1plus`.** Начни с [поиска специальных символов с AVX2](exp2/libcpp/lex.cc#L294), [быстрой проверки типов C++](exp2/gcc/cp/decl2.cc#L3184) или [повторного использования заголовков](lab5/libcpp/lex.cc#L4164).

* В [exp2](exp2/) лежат семь изменённых файлов обычного компилятора. [Шесть патчей](../next/patches/) показывают наш вклад. Из 111 422 строк во всех 17 файлах бо́льшая часть принадлежит проекту GCC. Патчи exp2 добавили 352 строки и удалили 12 вместе с комментариями и пустыми строками.
* В [lab5](lab5/) ещё девять файлов для опытного режима. Здесь вторая версия `lex.cc`. В [lab6](lab6/lex.patch) к ней добавились ещё 36 строк. Всего получилось 15 разных путей. Для lab5 поверх exp2 добавили 1 547 строк и удалили 19. В [changes](changes/) можно открыть только изменения. Это удобно для [большого парсера](changes/parser.patch).
* [Команда ig++](../src/igcc.c#L207) и [клиент](../next/launch/client.c) написаны на C. В обычном режиме драйвер GCC запускает нативный `cc1plus`. Python управляет [сеансом редактирования](../next/debug/runtime/), готовит исходники в рецепте релиза и проводит тесты. Часть кода C++ в рецепте хранится фрагментами `.inc`. Сейчас его можно прочитать в составе целого файла.

### Заголовки Qt в lab6

**[Полный исходник лексера lab6](lab6/libcpp/lex.cc#L4099)** и [короткая разница с lab5](lab6/lex.patch) показывают изменение на C++. Когда в собственном заголовке файла после `#pragma once` стоит буквальное включение вроде `#include <QMetaType>`, можно разделить часть работы между независимыми файлами. Дополнительные группы включает флаг `--angles` в [планировщике](../next/angles/assemble_lab.py). Восемь остальных единиц C++ берутся из lab5 без изменений.

Можно править лексер прямо в `compiler/lab6/libcpp/lex.cc`. Подготовь `../igcc-work` по инструкции ниже. В разделе «lab6» выше сначала проверь исходную версию первой командой. После правки вторая команда скопирует файлы в новое дерево без генерации кода. Третья соберёт пробный компилятор. Временная папка называется `lab5`, потому что сборка использует общий Makefile. Для точного повторения пакета с профилем расположения кода используй [архив исходников lab6](../next/angles/#по-русски).

### Отдельное исправление за пределами релиза

При вложенной проверке `requires` в пакете типов GCC 16.2 может завершиться с внутренней ошибкой. [В этой правке C++](../next/experiments/packcheck/constraint.patch) мы изменили ключи, по которым компилятор запоминает результат проверки. [Пример, временный обход и результаты](../next/experiments/packcheck/#по-русски) относятся к отдельной ветке экспериментов. В исходники пакетов выше правка не входит.

### Как получить все исходники

В [релизе lab6](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab6) скачай файл с окончанием `_source.tar.xz`. Скрипт сам найдёт внутри `distfiles/gcc-16.2.0.tar.xz` и проверит обе контрольные суммы. В автоматическом ZIP от GitHub будет только содержимое Git. На Linux из корня репозитория выполни команды для распаковки.

```sh
bash compiler/check
bash compiler/unpack lab6 igcc-lab_0.5.1.lab6_amd64_source.tar.xz gcc-with-igcc
```

В `gcc-with-igcc` получишь полное дерево для чтения и поиска в IDE. Первый аргумент выбирает файлы из текущей копии Git. `exp2` даёт обычную версию, `lab5` добавляет поддержку сеансов, `lab6` ещё и обновляет лексер. Для всех трёх подходят архивы lab5 и lab6. Нужна новая папка. Для точного повторения сборки пакета есть [отдельный рецепт](../next/angles/rebuild) внутри архива.

### Как поработать с C++ напрямую

На Debian 13 amd64 с [зависимостями](../next/BUILD.md) и установленным [exp2](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2) выполни [четыре команды выше](#compile-the-checked-in-c-directly). Эти команды соберут lab5. Для lab6 выполни `prepare`, затем [три команды для lab6](#lab6--shared-qt-headers). Запускай их от обычного пользователя. После правки в `compiler/lab5` достаточно повторить `compile` с новой выходной папкой. Если меняешь `exp2`, заново выполни `prepare`. По умолчанию задействованы два потока. Изменить число параллельных задач можно через `JOBS` от 1 до 12. Сборка ничего не устанавливает. Получишь рабочий компилятор до перестановки машинного кода с помощью BOLT. Для попадания изменений в пакет нужно также обновить его рецепт и проверки.

### Что проверили на Debian 13 amd64

Все 16 исходников совпали побайтово с файлами обеих поэтапных сборок. Проверили распаковку архива lab5. На готовой базе exp2 собрали `cc1plus` из файлов C++ напрямую. У этой сборки для разработки бинарник отличается от поэтапной сборки ещё до BOLT. В обычном режиме с exp2 совпали **56 из 56 пар**. Проверили 28 написаний флагов от C++98 до C++26 в режимах ISO и GNU, по одному корректному и ошибочному примеру. Сравнили коды возврата, вывод, диагностику, объектные файлы и зависимости. У [пакета из полного рецепта](../next/headers/RESULTS.md#насколько-можно-доверять-результату) своя проверка воспроизводимости.

---

These files contain modifications to GNU GCC 16.2.0 for igcc exp2 and lab5, recorded on 2026-12-29. Original copyright and license notices are preserved. [GPL](../COPYING) · [Notices and source distribution](../NOTICE.md)
