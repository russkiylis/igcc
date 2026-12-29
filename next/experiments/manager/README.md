# Two small changes to the GCC pass manager

[По-русски](#по-русски) · [Phase measurements](../pass_cost/)

**Keep the stock implementation.** On `sdktool/main.cpp` we avoided 56,662 callbacks and 52,110 local property updates. Compiling it took almost the same time. Even on the 20.5 second Lua `settings.cpp` sample the largest observed change was a quarter of one percent over four pairs. Neither change is in a package.

[manager.py](manager.py) produces one private GCC 16.2 `passes.cc` from a checked source file. All timed variants use the same `cc1plus` executable. Each switch leaves GCC's pass selection, the actual pass and the final accounting intact.

- `todo` skips the current-function callback only when the sole action is `TODO_verify_il`, checking is disabled and the current function matches. SSA and post-dominator assertions remain. Global work can release dominator data even then, so the global path stays intact.
- `masks` skips `update_properties_after_pass` when both provided and destroyed masks are zero. That saves 16 whole-graph dispatches on `main.cpp` in addition to the local updates.
- `both` combines the two. `normal` executes the original paths. `count` records activity in a separate run.

### Paired change in compile time

Negative values mean less time. Each row gives median control wall time and the median of paired changes. One warm-up round was discarded. Every four rounds balance positions and consecutive treatments. Each timed command uses `-c -o /dev/null` with the original flags, one at a time. No PCH, object cache, or saved parser state. File system caches may be warm.

| Input | Pairs | Control | todo | masks | both |
|---|---:|---:|---:|---:|---:|
| main | 8 | 1.407 s | ~0.00% | +0.07% | −0.04% |
| addkitoperation | 8 | 1.352 s | +0.04% | +0.04% | +0.01% |
| QtConcurrent tasks | 8 | 2.038 s | −0.02% | −0.03% | +0.04% |
| lexer | 8 | 0.663 s | −0.02% | −0.01% | −0.05% |
| messagemanager | 4 | 1.751 s | +0.09% | −0.01% | +0.07% |
| settings | 4 | 20.544 s | +0.04% | −0.25% | −0.20% |

After timing, real objects, dependency files, status and diagnostics were compared across all five modes and the separately built exp2 compiler. [28 additional cases](edge_manager.py) exercise C++98 through C++26 in selected modes, optimizations, enabled checks, exceptions, debugging, warnings, invalid code and compiler dumps. The `-fchecking=1` case must record zero skipped verification callbacks.

### Recheck or repeat

```sh
python3 -B next/experiments/manager/test_manager.py
python3 -B next/experiments/manager/verify_manager.py
```

Use `--source` with the GNU 16.2.0 source root to regenerate the changed unit and check its hash. For a fresh private build, use the existing exp2 research tree, Clang 19, training profile and plugin workload inputs described in [pass_cost](../pass_cost/). The first four workloads were collected with the `observe.py` from commit `43c1b44`. A later debug profiling check left its `jobs()` unchanged. Compiler, script and report hashes are recorded.

```sh
cd next/experiments/manager
JOBS=2 bash build "$WORK" "$WORK/manager"
tool="$WORK/manager/cxx"
python3 -B timing.py "$tool" "$CREATOR" "$QT_TASK" basic.json.gz --rounds 8
python3 -B timing.py "$tool" "$CREATOR" "$QT_TASK" heavy.json.gz --rounds 4 --cases messagemanager settings
python3 -B edge_manager.py "$tool" edges.json.gz
```

## По-русски

**В рабочем компиляторе оставляем исходный диспетчер.** У `main.cpp` получилось убрать 56 662 пустых вызова при отключённой проверке, 52 110 обновлений свойств без изменения значения и 16 обращений к графу функций. Вместе это сократило медиану парного времени всего на 0,04%. На тяжёлом `settings.cpp` лучшая разница составила 0,25% по четырём парам. Делать из неё прогноз для проекта рано.

Четыре режима переключаются внутри одной сборки GCC 16.2. Отличия в расположении кода между разными исполняемыми файлами исключены из сравнения. В таблице время компиляции до объектного файла с выводом в `/dev/null`. Минус означает сокращение времени. Прогрев не учтён. Порядок вариантов меняется по кругу так, что каждый успевает побывать на каждом месте и сразу после каждого из остальных.

После замеров отдельно записали настоящие файлы. Сравнили объекты, зависимости, сообщения и статус с исходной веткой и установленным exp2. Проверили 28 дополнительных примеров, включая ошибочные программы и дампы. С `-fchecking=1` оптимизация пропуска пустых проверок осталась выключенной. Вывод относится к проверенной выборке. Команды для проверки и повторения находятся выше.
