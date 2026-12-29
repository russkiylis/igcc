# Repair the integer boundary and recheck the object

**Three more Qt object files now match the regular compiler.** That brings this sample from 9/13 to 12/13. The subtraction on line 137 of `getoperation.cpp` remains a counterexample. Results still require an independent full compile. [По-русски](#по-русски)

The [previous experiment](../bounds/) recorded the early and late comparison. The [new implementation](adjust.inc) follows the scalar integer constant rule in GNU GCC 16.2 `gcc/match.pd` near lines 7388–7411. It retains the original operator and literal, verifies that the observed GIMPLE instruction has exactly the predicted operator, operand width, signedness and bound, and applies the same rule to the new comparison. The [Python model](predicate.py) independently checks the recorded result, including an inverted branch.

| Source edit | Original GIMPLE | Corrected GIMPLE |
|---|---|---|
| `count() < 2` → `count() <= 2` | `value <= 1` | `value <= 2` |
| `count() > 4` → `count() >= 4` | `value > 4` | `value > 3` |
| `i < 10` → `i <= 10` | `i <= 9` | `i <= 10` |

**Limits.** One toggle at a time. Right-side literals with magnitude 2 through 1,000,000 on 32- or 64-bit integer operands. No generalized arithmetic proof. The five positions on the large `settings.cpp` sample remained identical. All 18 small programs (signed positive, signed negative and unsigned bounds, six operators) matched the reference object and exit code. Compiler binaries, input hashes, edit positions and the remaining failure are checked against the [archived reports](results/).

~~~sh
python3 -B test_predicate.py
python3 -B verify_normal.py
~~~

On the experiment host use `python3 -B run_normal.py MODE ARCHIVE TASK_SOURCE new.json.gz` with `small`, `qt` or `large`. Both [runners](../bounds/probe_bounds.py) use the same setup as the [earlier screen](../expression_sites/).

## По-русски

**После исправления совпали 12 из 13 объектов Qt вместо 9 из 13.** Заново вычисляем границу сравнения, когда число стоит справа. До изменения сверяем предполагаемую старую границу и знак с тем, что реально оставил GCC. Для проверки есть отдельная модель на Python.

Например, после замены `i < 10` на `i <= 10` во внутренней команде компилятора остаётся `<=`, а 9 меняется на 10. Исправились три реальных случая. На пяти позициях в `settings.cpp` совпадение сохранилось. В 18 небольших программах проверили ещё и результат выполнения. На строке 137 в `getoperation.cpp` вычитание по-прежнему приводит к разным объектам. Для приёмки обязательна независимая полная компиляция. В пакеты этот опыт не входит.
