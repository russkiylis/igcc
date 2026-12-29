# A comparison with a call and a subtraction

**13 out of 13 selected Qt edits now have the same object and dependencies as a fresh compile.** Last time [one failed](../normalize/). This is an experimental GIMPLE rewrite. It is excluded from the packages. [По-русски](#по-русски) · [Evidence](results/)

In `getoperation.cpp` line 137 the edit changes `i < keys.count() - 1` to `i <= keys.count() - 1`. A fresh GNU GCC 16.2 compile can turn the second expression into `keys.count() > i` under its ordinary signed overflow rules. Changing just the predicate leaves the wrong instruction sequence in the saved body.

The [new rule](subtract.inc) requires a widening integer conversion, an adjacent nonthrowing call, a signed offset of −1 and single-use results. It preserves the call, places the conversion after it, replaces both operands and removes the dead offset. The conversion only reads a value already present in SSA. The rule requires undefined signed overflow. With `-fwrapv` it keeps the subtraction. Unsigned arithmetic also retains it. For example, subtracting one from unsigned zero gives the largest value, whereas comparing zero directly to zero with `>` would be false.

* The same 13 source positions, including the three previous bound repairs, are checked against fresh objects, dependencies, status and diagnostics at `-O0 -g0`.
* Eight executable controls check the returned value and a call counter. Four use the simplification. Four leave the offset intact, including signed minimum with wrapping enabled and unsigned zero.
* The selected Qt positions are a regression suite used while developing the rule. They do not measure success on unfamiliar edits. An independent ordinary compilation remains mandatory. No build-speed claim follows from this correction.

~~~sh
python3 -B test_edges.py
python3 -B verify_arithmetic.py
~~~

## По-русски

**Устранили последнее из известных расхождений на этой выборке.** В 13 точках Qt результат совпал с отдельной компиляцией. Раньше совпадали 12 из 13. Изменение осталось исследовательским, в пакеты оно не входит.

В строке 137 файла `getoperation.cpp` замена `<` на `<=` меняет ещё и то, как GCC упрощает арифметику. Для обычных знаковых чисел сравнение `i <= keys.count() - 1` можно свести к `keys.count() > i`, когда переполнение считается неопределённым. При `-fwrapv` или беззнаковом результате это уже неверно на границе диапазона. В этих случаях сохраняем вычитание.

На восьми маленьких программах проверили и ответ, и количество вызовов функции со счётчиком. На исходных файлах Qt сверили объекты, зависимости, диагностику и коды выхода с контрольной сборкой. Это проверка исправления на знакомых примерах. Для произвольного кода независимая компиляция по-прежнему обязательна.
