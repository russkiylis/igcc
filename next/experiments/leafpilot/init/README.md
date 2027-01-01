# Loading a C++ frontend once for several inputs

**Sharing startup helped batches of tiny files on a Mac. Four Qt Creator
files took about the same time.** This is a standalone compiler experiment.
The [native kit](../) rejects its executable. [По-русски](#по-русски)

## Measurements

A single GCC 16.2.0 cross compiler on arm64 macOS emitted x86-64 Linux
assembly and dependencies. Each command processed an independent file.
The total includes child startup, command dispatch and waits. It ends
before the output checks. The build used no PCH, previous objects, reused
headers or parser snapshots. There was no assembler or link step.

| Inputs | Rounds | Direct, ms | Warm, ms | Direct / warm | Fork / warm |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2 small files, `-O0 -g` | 4 | 75.52 | 68.66 | 1.057× | 0.981× |
| 24 small files, `-O0 -g` | 12 | 750.33 | 484.42 | 1.664× | 0.992× |
| 24 small files, `-O2` | 12 | 760.65 | 457.19 | 1.692× | 0.992× |
| 4 Qt Creator files, `-O0 -g` | 4 | 8615.06 | 8654.78 | 0.989× | 1.013× |

Times are medians. Ratios are medians of **paired** wall times in the
[original measurements](results/mac.json). The two numbers in each raw
measurement are elapsed time and child CPU time in nanoseconds. The warm
path beat direct execution in all 24 measured rounds with 24 small files
and one of four Qt rounds. The two-file result is sensitive to noise.

The [test harness](bench.py) compares four paths in rotated order using
the same executable. Each path gets an untimed warmup.

- **Direct** starts a new compiler for each file.
- **Exec** starts one batch driver. Each child reloads the same executable.
- **Fork** creates the child at entry to `toplev::main`. Each child still
  does its own general GCC initialization.
- **Warm** shares general GCC initialization, global option defaults and
  garbage collection heuristics. It forks **before** decoding the input
  options. The child sets its own original arguments for SARIF, expands
  response files and continues through normal processing.

Fork and warm were close on the small inputs. Avoiding a fresh executable
load accounts for most of the observed gain. Sharing more of GCC's
initialization through this point offered little extra benefit. No builtins,
preprocessor, parsed C++ state or code generation state are shared between
files. Cross compiler startup on macOS can differ markedly from native Linux.

## Reproduce in the isolated lab

Use a prepared native GCC build as described in the [parent directory](../).
The build creates a private backend archive and consumes a fresh output path.
The optional Qt run uses four QmlPuppetCommunication sources, Qt 6.8.2 and
the private header root. On the cross host, point `--sysroot` at the
extracted headers. Each output JSON must be new.

```sh
bash build "$work" "$out"
python3 -B bench.py "$out/cc1plus" "$out/small.json" --units 24 --rounds 12
python3 -B bench.py "$out/cc1plus" "$out/opt.json" --units 24 --rounds 12 --opt 2
python3 -B bench.py "$out/cc1plus" "$out/qt.json" --qt "$source" --private "$private" --rounds 4
```

The [batch code](batch.inc) processes a fixed list sequentially in a
single-threaded parent. Children report individual exit codes. The harness
checks every assembly and dependency file, rejection followed by recovery,
macro isolation, an argument file, parseable fix-its and SARIF including
the per-input arguments. Only SARIF timestamps are dropped. The protocol
reserves stdout for status records. It is limited to controlled files and
flags. Plugins, stdin input, arbitrary driver invocations, concurrent builds
and IDE integration are outside this test.

## По-русски

Один и тот же `cc1plus` запускали четырьмя способами. В обычном режиме
каждый исходник заново загружает исполняемый файл. В режиме Exec общий
процесс создаёт потомков, которые тоже заново загружают компилятор.
В режиме Fork каждый потомок сразу получает копию загруженного образа.
В режиме Warm родитель ещё и выполняет общую инициализацию GCC до разбора
флагов. У каждого потомка свои аргументы, препроцессор, парсер и результаты.

На Mac для 24 маленьких файлов режим Warm выиграл примерно в 1,66–1,69 раза.
Почти весь эффект дал уже Fork. Для четырёх файлов Qt Creator измеримый
выигрыш не подтвердился. Время в таблице дано за всю группу файлов,
коэффициенты рассчитаны попарно. Сравнивались ассемблерные файлы и
зависимости. Сборки объектов и линковки в этом опыте нет.

Проверили восстановление после ошибки, изоляцию макросов, передачу
аргументов через файл, координаты исправлений и SARIF. Одновременно
работает один потомок. Тестовый протокол занимает стандартный вывод.
Образ остаётся в лаборатории и в пакет не попадает.
