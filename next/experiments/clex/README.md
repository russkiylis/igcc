# Reading runs of ordinary C++ tokens

**Names and punctuation made up 97.6% of tokens on three Qt Creator files.** A shorter C++ lexer loop helped on generated macro expansions. The first cross-compiler run on Qt showed no clear gain. This is a private GCC 16.2 experiment, outside the installed toolchain. [По-русски](#по-русски)

## How the experiment works

The ordinary parser asks the C-family lexer for one token, completes C++ keyword handling and returns to a loop that also handles modules, early pragmas and long byte arrays. The trial keeps processing names and punctuation in a smaller loop. It reads each token with its virtual source location and finishes it **before** requesting another one. This preserves file transitions, implicit `extern "C"`, keyword warnings and their suppression state.

The inner loop ends at a buffer boundary, EOF or a token that needs the C-family lexer. When it has already fetched a nontrivial token, it resumes the existing lexer switch at that token. There is no prefetch queue or rewind. The first read can load a PCH and always uses the original routine. The experiment also leaves modules, preprocessing-only mode, Objective-C++, active GCC timers and ongoing byte-array recognition on the original loop.

[The generator](generate.py) checks the parser, lexer and token enumeration against source digests. It preserves the original `c_lex_with_flags` and builds a separate continuation from the pinned function body in the private build directory. Both paths share one C++ token finalizer. The public repository carries the transformation. The build creates private copies of the two translation units, their objects and the checksum.

## Local measurements

A separate counting build on macOS targeting x86-64 Linux observed 2,660,200 ordinary tokens out of 2,726,370 on three [Qt Creator inputs](../qtscreen/). Of these, 2,099,045 belonged to runs of at least 64 ordinary tokens. This counts opportunities in the token stream. Buffer boundaries and the byte-array recognizer can shorten actual runs.

The final test used one image and balanced pairs. Ratios below one mean shorter elapsed time. The A/A column compares two runs of the control path. A/A was a separate series with other compilation work on the machine, so it only illustrates timing variation.

| Input | Trial / control | A/A | Wins |
|---|---:|---:|---:|
| 800,000 semicolons | 0.9752 | 1.0141 | 5/8 |
| 800,000 semicolons from 50,000 macro invocations | 0.9237 | 0.9781 | 8/8 |
| 40,000 repeated declarations | 0.9695 | 1.0273 | 7/8 |
| Three Qt Creator files | 1.00005 | — | 6/12 |

The Qt median CPU ratio was 1.00359. Assembly, diagnostics and dependencies matched within each paired run. Results on long punctuation streams say little about whole-project builds. These tests invoked `cc1plus` directly with `-O2`, without a build cache or PCH.

The [compatibility suite](check.py) compared both modes against an independent baseline on 53 inputs, including invalid code, pragmas, macro locations, digraphs, comments, compatibility warnings, C++26 `#embed` and token-buffer boundaries. All 106 comparisons matched. The [PCH suite](pch.py) separately tested the four combinations of writer and reader modes within a single binary, required evidence of a real PCH load and compared assembly against plain inclusion. All four matched. This does not test exchanging PCH files across compiler builds.

## Reproduce on x86-64 Debian

Start with the private [GCC 16.2 build](../../BUILD.md). Set `work` to the directory containing `src-igcc` and `native`. Set `qmlcomm` and `private` as described in [qtscreen](../qtscreen/). Use a fresh output directory for every invocation.

~~~sh
set -eu
d=next/experiments/clex
out=$(mktemp -d "$work/clex.XXXXXXXX")
bash "$d/build" "$work" "$out/image" paired
image=$out/image/cc1plus
python3 -B "$d/run.py" "$image" "$out/timing" --rounds 8
python3 -B "$d/run.py" "$image" "$out/control" --rounds 8 --negative
python3 -B "$d/verify_lexer.py" "$out/timing/report.json" "$out/control/report.json"
python3 -B "$d/../qtscreen/run.py" "$image" "$out/qt" --switch clex \
  --group legacy --rounds 4 --source "$qmlcomm" --private "$private"
python3 -B "$d/check.py" "$work/native/optimized/gcc/cc1plus" "$image"
python3 -B "$d/pch.py" "$image"
python3 -B -m unittest discover -s "$d"
~~~

The harness sets `IGCC_TEST_CLEX` only in a child process. Mode 0 uses the control path. Mode 1 requests the trial where allowed. A mode marker confirms which setting reached the test image. The repeated source names in fresh output directories differ, so the cross-run verifier checks generated source, diagnostics and assembly while comparing dependency digests within each run.

## По-русски

На трёх файлах Qt Creator имена и знаки составили 97,6% токенов. Вместо возвращения из лексера в большой цикл после каждого такого токена пробуем обрабатывать их подряд. При этом каждому токену сразу назначаем исходную позицию и выдаём предупреждения. Перед сложным токеном, концом файла или ростом буфера возвращаемся к обычной обработке.

На искусственном примере с 50 тысячами раскрытий макроса время на Mac сократилось на 7,6%. В трёх файлах Qt Creator выиграли 6 пар из 12, медианная разница оказалась около нуля. Все 106 сравнений с отдельным компилятором и четыре сочетания записи и загрузки PCH совпали. Производственный компилятор оставляем без изменений.
