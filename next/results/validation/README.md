# igcc 0.5.0~exp2 · package validation

**Each report links the measurements to the actual compiler binaries.** The [verification script](../../tests/evidence.py) compares fingerprints for the driver and front ends in the reports with the package’s `build-info`. The reference uses original GNU 16.2.0 programs built from the same upstream archive. A separate performance baseline uses Debian GCC 16.2.0.

| Host | C objects / rejections | C++ objects / rejections | Focused checks | CMake and CTest |
| --- | ---: | ---: | ---: | --- |
| [Ryzen 5 3600](amd64/) | 1,465 / 35 | 975 / 525 | 202 | 13, 14, 15, 16 |
| [Core i3 M 380](intel/) (exp1) | 1,465 / 35 | 975 / 525 | 202 | 13, 14, 15, 16 |
| [ARM64 VM](arm64/) | 1,464 / 36 | 975 / 525 | 94 | 13, 14, 15, 16 |

- The same 1,500 C and 1,500 C++ inputs were submitted on each host. These are repeated checks on different processors. An object counts when the programs produced identical bytes. A rejection counts when both rejected the input with matching output. The sample deliberately includes invalid code. The [sampler](../../../tests/differential.py) compiles files without applying DejaGNU directives or running the resulting code.
- All three hosts exercised 32 C++ configurations with linking and caching, plus 32 C configurations. [The C++ test](../../tests/standards.py) covers the compiler’s dialect switch spellings and the separate version selectors. C++26 remains experimental. Earlier versions run an installed GCC of the requested major version.
- Focused checks include line handling, files at buffer boundaries, plugin loading, PCH and diagnostics. x86 adds checks of target options. These checks are separate from the no-PCH timing tests.
## Selected GCC regression suites

The exp2 results match unmodified GNU 16.2.0 record for record across six C++ groups. An expected failure (XFAIL) and an unsupported case each count as an outcome. Only PASS counts as a pass.

| Host | Outcomes | PASS | Unsupported | Expected failure |
| --- | ---: | ---: | ---: | ---: |
| [Ryzen](amd64/upstream/) | 24,656 | 24,439 | 200 | 17 |
| [ARM64](arm64/upstream/) | 24,569 | 24,295 | 257 | 17 |

**What the execution tests caught.** In both internal exp1 packages, incomplete driver specs omitted the linker’s unwind header on the tested defaults. This broke 206 execution checks per target. The corrected package generates a complete spec file and retains the target defaults. [Compare the four pairs of original result tables](../../tests/unwind_history.py). The compiler programs stayed identical between package revisions.

The Intel row and QtCore benchmark are historical exp1 results. We tested the [final amd64 package on Intel](../qt6/intel/) separately for executable, shared-library and standard library exception handling. We did not rerun the full Intel matrix.

See [how to run the tests](../../tests/) and [the Qt test results](../qt6/).

## По-русски

Проверили пакеты на двух x86 и виртуальной ARM64. Сверку с исходным GNU GCC 16.2.0 и сравнение скорости с комплектом Debian проводили отдельно. [Проверка отчётов](../../tests/evidence.py) связывает результаты с контрольными суммами программ из пакета.

На каждой машине использована одна выборка из 1 500 входов C и 1 500 C++. Это 3 000 разных примеров, повторённых на трёх машинах. В таблице через дробь указаны число побайтно одинаковых объектов и число одинаковых отказов. Среди входов есть намеренно ошибочные программы. Набор не исполняет полученный машинный код и не учитывает директивы DejaGNU.

На каждом стенде отдельно проверили 32 конфигурации C++, включая линковку и кеширование, и 32 конфигурации C. Проверка написаний `-std` не означает полной поддержки всех возможностей стандарта. C++26 экспериментальный. CMake и CTest прошли с выбором GCC 13, 14, 15 и 16. Для старших и младших диалектов можно использовать движок 16.2. Выбор конкретной версии 13–15 запускает установленный оригинал.

Точечные тесты проверяют обработку строк и границ буферов, плагины, PCH и диагностику. На x86 также проверены особенности флагов процессора. В замерах скорости PCH выключены.

В шести выбранных группах тестов GCC на Ryzen и ARM64 все результаты exp2 совпали с контрольной сборкой GNU 16.2. Число успешных проверок указано в колонке PASS. В общую сумму отдельно входят неподдерживаемые случаи и ожидаемые ошибки.

В раннем exp1 по 206 запусков на каждой архитектуре завершились с ошибкой. Из-за неполного файла правил линковки в программах не хватало заголовка для обработки исключений. В exp2 восстановили полные правила GCC. [Скрипт сверки](../../tests/unwind_history.py) проверяет переход каждой из этих ошибок в успешный результат и отсутствие других изменений.

Строка Intel в таблице и замер QtCore относятся к exp1. На готовом amd64-пакете exp2 на том же [Intel](../qt6/intel/#по-русски) повторили проверки исключений внутри программы, на границе общей библиотеки и в стандартной библиотеке C++.
