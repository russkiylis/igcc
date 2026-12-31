# Identify the assembler's ordinary inputs

[По-русски](#обычные-входы-ассемблера)

The [first probe](../featureasm/) required a single assembly input. On Debian, the plain GNU as dependency record contained **two distinct names**, one assembly file and one C++ file. The driver used a temporary assembly name. The experiment here asks what can be established about those inputs without accepting arbitrary files by extension.

## Conditions

* Use a fresh, private test directory, fixed synthetic source, trusted compiler and stable tools. Exercise all four [external-input cases](../featureasm/) first. The assembler and driver must report each dependency. The C++ depfile and assembly must stay identical while the expected objects change.
* For an explicit `gcc -S` output, the direct assembler record must name exactly the bound assembly file and the known primary C++ input. The latter must also appear first in the compiler depfile. Only the original spelling and its literal absolute form are admitted. The files must be regular with a single hard link and no redirected path. Read and verify their bytes before and after the experiment.
* The ordinary compiler's temporary `.s` has no trusted identity from a depfile alone. Keep refusing it. For a separate invocation, a private `-B` adapter observes the assembler's original arguments once. It accepts a restricted GNU as command layout and a regular assembly file in the dedicated temporary directory. It records the exact path and content digest, then executes the original assembler with those arguments.
* A positive result for this observed invocation additionally requires matching assembly bytes from the independent `-S` run. The assembly dependency name must match the exact argument. The resulting object and C++ depfile must match the ordinary driver. Any additional input, unknown option or missing evidence prevents a positive result.

This checks input identity on tiny synthetic files. No compiler package or measured Qt path uses the adapter. The ordinary C++ input checks and search history remain essential. Seeing the expected files in a Make-style dependency list cannot establish that every possible assembler operation is recorded.

### Why diagnostics are part of correctness

The [small diagnostics test](test_diagnostics.py) changed an assembler include while keeping the C++ source fixed. With Clang targeting Linux x86-64, adding an assembler warning preserved the depfile, object bytes and zero status but changed stderr. An assembler error produced the same C++ depfile and a failed command. A cache must preserve the observable status and diagnostics as well as the files.

## Debian cross-check

With Debian x86-64 and GCC 16 the four external-input cases passed. The direct invocation with a known assembly path passed too. The ordinary driver correctly refused its unbound temporary name. The first adapter run declined the unfamiliar option order. The optional `--describe` report identified the exact `--gdwarf-5 --64` prefix. After explicitly admitting that pair, the observed assembly matched the independent `-S` bytes. The object and depfile also matched the ordinary compiler and the two captured names passed the check. The helper still rejects reordered arguments, other DWARF versions and extra flags.

## Run

```sh
lab=next/experiments/regions/featureasmproof
python3 -B -Werror -m unittest discover -s "$lab" -v
python3 -B -Werror "$lab/known_inputs.py" \
  --cxx /usr/lib/igcc/toolchains/16/bin/g++ --scratch /work
```

Only the temporary directory receives the adapter and local traces. The process removes it on exit. The default output contains booleans.

# Обычные входы ассемблера

[Первый пробник](../featureasm/) требовал ровно один вход. На Debian в обычном списке GNU as оказалось **два разных имени** с расширениями `.s` и `.cpp`. Вызов через драйвер использовал временный ассемблерный файл. Разрешать произвольные файлы с такими расширениями опасно.

В этом опыте точно знаем основной исходник и полученный через `-S` файл. Проверяем соответствие имён, содержимого и вида файлов, отсутствие символьных ссылок и дополнительных жёстких имён. Первым в списке зависимостей компилятора должен идти тот же основной исходник. Любой третий вход вызывает отказ.

Для обычного драйвера по одному списку зависимостей нельзя доказать, какой временный файл он сам передал ассемблеру. Этот случай оставляем под запретом. В отдельном запуске через `-B` временная программа фиксирует реальные аргументы GNU as, имя и отпечаток файла. Затем передаёт исходные аргументы тому же ассемблеру. Нужны точное совпадение имени и байтов с независимым результатом `-S`, а также совпадение объекта и зависимостей с обычным вызовом G++.

В [отдельной проверке](test_diagnostics.py) с Clang для Linux x86-64 добавили предупреждение в подключаемый ассемблерный файл. Код завершения остался нулевым. Объект и зависимости тоже совпали, однако в stderr появилось сообщение. Если вместо предупреждения потребовать ошибку, список зависимостей C++ снова тот же, но компиляция завершается неудачей. Поэтому сравниваем и содержимое файлов, и диагностику, и код завершения.

На Debian x86-64 с GCC 16 прошли четыре случая с внешними зависимостями и прямой запуск с заранее известным именем. Обычный драйвер ожидаемо отказал. Первый запуск с адаптером выявил неожиданный порядок аргументов. Через `--describe` установили точный префикс `--gdwarf-5 --64`. Добавили эту пару в список разрешённых и повторили опыт. Временный файл совпал до байта с результатом `-S`, а объект и зависимости совпали с обычным вызовом G++. Обе записи ассемблера опознаны. Перестановки, другие версии DWARF и дополнительные опции по-прежнему вызывают отказ.

[Команды выше](#run) работают на маленьких синтетических файлах. Все временные данные удаляются при выходе. В установленные пакеты и текущие замеры Qt этот механизм не входит. За пределами опыта по-прежнему требуется полная проверка исходников, зависимостей и путей поиска.
