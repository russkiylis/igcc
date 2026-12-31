# Checking class lookup on errors and fallback paths

**GCC 16.2 and the class lookup trial agreed in 4,128 three-way
comparisons.** A separate compiler re-ran both original searches for
each of 64,056 predicted misses. Neither search found an unexpected
binding. These tests run on macOS arm64 targeting Linux x86-64.

| Suite | Cases | Accepted | Rejected | Unsupported | Predicted misses checked |
|---|---:|---:|---:|---:|---:|
| [Additional GNU tests](results/broad.json) | 3,817 | 2,557 | 1,254 | 6 | 60,718 |
| [Focused lookup and recovery](results/focus.json) | 291 | 117 | 174 | 0 | 2,398 |
| [Constant evaluation](results/semantic.json) | 20 | 10 | 10 | 0 | 940 |

## What was compared

The [runner](audit.py) uses three distinct binaries. The first is
unmodified `cc1plus`. The second has the [actual early return](../earlytypes/)
with no selector. The third runs [the independent check](../bindingcounts/)
and keeps the usual GCC result. Only the third emits a counter record.
The runner checks that record and removes it before comparing exact
diagnostic bytes. It checks exit status, assembly and the dependency
file, including whether an output exists after an error. It stops on
a compiler crash, an internal error, a malformed counter, a false
prediction or any output difference.

These are differential checks. An accepted case compiled successfully
under the selected flags. A rejected one emitted an error. Six GNU
tests reached GCC's unsupported-feature diagnostic. The categories
describe what the reference compiler did. The experiment does not run
DejaGNU directives, assemble or execute GNU tests, or claim conformance.

### Additional GNU inputs

The earlier class tests covered lookup, inheritance, overloads, parsing,
templates, conversions and miscellaneous cases. The new selection draws
from thirteen other directories under `gcc/testsuite/g++.dg`, including
modern dialects from `cpp0x` through `cpp26`, diagnostics, concepts,
coroutines and warnings. The runner excludes source bytes present in
the earlier selection and deduplicates the new inputs. It accepts
files shorter than 9,000 bytes containing a named class, union or
struct and excludes `#`, explicit test options and expected ICE markers.
The exact order, content and dialects are pinned in the corpus hash.

The shortcut actually proved a miss in 3,575 of these cases, including
1,140 rejected inputs. At least one lookup fell back to the normal
algorithm in 2,198 cases, including 613 rejected inputs. The groups
can overlap within one translation unit.

### Recovery and counterexamples

[The self-contained suite](regress.py) covers class scope re-entry,
hidden friends, a nested type shadowing a name from an enclosing class,
anonymous unions, conversion operators, dependent bases, virtual
inheritance, constrained members, explicit object parameters and
name-independent declarations. Common sources run under ISO and GNU
dialects from C++98 through C++26. Newer features use their own language
modes. Additional cases enable `-fmodules`, `-fchecking=2` and
`-pedantic-errors`.

The 174 erroneous cases include 56 parser recovery checks with a repeated
comma, a broken array bound, a missing semicolon or an incomplete enum
initializer. Every case requires an initial error followed by a second
error in another class at `continued.cc:710`. Every such case exercised
both the shortcut and fallback. Three cases with `-fmodules` invoked the
two-argument lookup 20 times and made zero shortcut attempts. This
specifically tests the module guard. It does not import a module.

[The semantic suite](semantic.py) combines lookup through bases,
friend lookup, type/value shadowing, conversions, an anonymous union
and nested aliases. On the target ABI, constant evaluation must produce
160. The correct `static_assert` passed and the wrong answer 161 failed
in each of ten ISO/GNU modes from C++14 through C++26.

## Reproduce

Use the [native build workspace](../../BUILD.md). Run from this directory.
Set `gnu` to a complete, pristine GCC 16.2 source tree with the testsuite.
The two focused suites do not read the GNU testsuite. Keep all output
and compiler directories private.

~~~sh
out=$(mktemp -d "$work/earlyaudit.XXXXXXXX")
bash ../earlytypes/build "$work" "$out/base" base
bash ../earlytypes/build "$work" "$out/leaf" leaf
bash ../bindingcounts/build "$work" "$out/witness" probe
base="$out/base/cc1plus"
leaf="$out/leaf/cc1plus"
witness="$out/witness/cc1plus"
python3 -B regress.py "$base" "$leaf" "$witness" "$out/focus.json" --jobs 2
python3 -B semantic.py "$base" "$leaf" "$witness" "$out/semantic.json" --jobs 2
python3 -B audit.py "$base" "$leaf" "$witness" "$out/broad.json" --source "$gnu" --jobs 2
GCC16_SOURCE="$gnu" python3 -B -Werror -m unittest discover
~~~

The runner uses a separate temporary working directory for each input,
fixed relative filenames and a minimal environment. Reports contain
only aggregate counters, the corpus fingerprint and the host OS and
architecture. Input code, generated files and diagnostic text stay in
the temporary directory. No remote service is involved.

## Assessment

The evidence supports an isolated package trial using only the release
patch. Keep the selectors and counters in test images. Before adoption
in the default package, repeat with the native x86-64 compiler, compare
the integrated image with the same build without the patch, and check
a linked Qt workload. This exercise does not establish a full-build
speedup, validate module imports or cover arbitrary third-party code.

## По-русски

В 4 128 случаях сверили штатный GCC, сам ускоренный поиск и отдельную
сборку, проверяющую каждый предсказанный промах. Совпали коды возврата,
сообщения, ассемблерные листинги и файлы зависимостей. Сборка со
счётчиками выполнила штатный поиск во всех 64 056 спорных местах.
Ошибочных предсказаний на этих входах не обнаружено.

В 174 специально подготовленных случаях компилятор должен после первой
ошибки найти следующую в другом классе на заданной строке. Во всех
случаях сработали оба пути поиска и сохранились обе диагностики.
Ещё десять пар проверяют вычисление выражения во время компиляции.
Ответ 160 принят, ошибочный ответ 161 отклонён во всех десяти режимах.

Для пробного пакета результат обнадёживает. Перед включением по
умолчанию стоит повторить проверку на нативной x86-64 сборке и собрать
проект Qt до готового приложения. Проверка работала на Mac с целевой
платформой Linux x86-64. Готовые программы здесь не запускались.
