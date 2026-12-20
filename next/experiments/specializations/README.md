# Comparing C++ template specializations

This experiment is separate from the Debian package. It targets the specialization tables in [GNU GCC 16.2.0](https://github.com/gcc-mirror/gcc/blob/releases/gcc-16.2.0/gcc/cp/pt.cc#L1705). The source hash must match the version in the [review ledger](../../review/notes.tsv).

The original function enters a special type-comparison context before testing whether two entries even point at the same template. The trial checks that pointer first. Different templates already short-circuit the original comparison. For equal templates we keep all three counters, argument comparison and the constraint check on variable templates. In particular, identical argument pointers alone cannot establish equivalence.

The control and trial reuse the same locally built GCC objects, optimizer settings, training profile and ThinLTO cache. A second Makefile builds an isolated `pt.o`, generates the compiler checksum again and relinks `cc1plus`. Neither measured program uses BOLT. The third program writes counters and stays out of the timings. This also measures how much work is available for a future index. A high count of discarded probes may cost very little time.

## Reproduce

Use the native [compiler build](../../BUILD.md) and installed igcc from the same source on Debian. Run as a regular user from the repository root. Keep the GCC build tree until the trial has finished. Set `archive` to the [pinned Qt sample](../../../bench/github/README.md). Start with a new output directory.

```sh
set -eu
here=next/experiments/specializations
work="$PWD/build/gcc16"
out="$PWD/build/spec-01"
archive="$PWD/qt.tar.xz"
bash "$here/build" "$work" "$out"
python3 -B bench/github/quick.py run "$archive" "$out/time.json" \
  --base "$out/control/cxx" --candidate "$out/early/cxx" --rounds 4
python3 -B "$here/counts.py" "$out/counts.json" "$out/time.json" \
  --archive "$archive" --compiler "$out/count/cxx"
```

The speed test warms both programs and reverses the order in adjacent runs. Rerun `counts.py` without `--archive` and `--compiler` to check existing results. The instrumented program must emit the same objects and diagnostics once the counter line has been removed.

## Что проверяем

При поиске специализации GCC сравнивает шаблон, аргументы, а иногда и ограничения. В прототипе сначала проверяем, совпадают ли сами шаблоны. Для разных шаблонов можно сразу вернуть отрицательный ответ. Изменение затрагивает только этот случай. Результат проверки аргументов при той же паре указателей всё ещё может зависеть от контекста.

Счётчики собираем отдельным запуском. `probes` считает вызовы сравнения в таблице, `different_template` показывает число разных шаблонов, `matches` учитывает успешные сравнения. `lookups` и `hits` относятся к поиску через `retrieve_specialization`. Счётчики `pairs` и `identical_pairs` охватывают все сравнения аргументов через `comp_template_args`. У этих групп разные знаменатели.

Критерий для продолжения работы — устойчивое сокращение времени всей компиляции, включая тяжёлые файлы Qt. Даже хороший результат на этой выборке потребует независимого повтора, проверки диагностики и тестов GCC.
