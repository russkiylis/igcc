# Contributing

**A slow build or a small example with a different result is useful.** English and Russian reports are both welcome. Start with a fresh build directory and share only material you have permission to publish.

## Report a slowdown or compiler difference

1. Record `dpkg-query -W igcc`, `ig++ -dumpfullversion`, the baseline driver and its `-dumpfullversion`, `uname -m`, CPU, memory, job count, linker and the build type. A slow clean build and a slow edit need separate reports.
2. Run the same command with `IGCC_TRACE=1`. Compare to GCC with `IGCC_DISABLE=1` in a separate directory. Clear the relevant PCH and object files when switching the compiler.
3. Give exact flags, expected and observed output, and the smallest public reproducer. For timings, include every run, cache mode and order. [igcc-pilot](pilot/README.md) helps with CMake. A no-op Ninja invocation does not count as a fresh edit.

Please remove personal paths, proprietary code, tokens, private hostnames and secret macro values. Compiler diagnostics, preprocessed output, build trees and full command lines may contain them. [igcc-log](feedback/README.md) is opt-in. Review excerpts before sharing them. For a security-sensitive report use a private channel with the maintainer.

## Propose a change

- Identify the GCC release and source function. Keep the baseline, patch and workload fixed. Screen for speed before paying for full validation. Include a slower case if you find one.
- Compare using the same flags, PCH and unity disabled, and the same linker, cache policy and job count. Separate wall time, maximum process RSS and diagnostic changes. Verify the program and compare artifacts after timing.
- Preserve a portable path. The amd64 package must run on the older Intel without AVX. Keep x86-specific code out of the arm64 package.
- Explain the origin and license of any third-party material. Submit only changes you can distribute under the [project terms](NOTICE.md).

From a full clone, the following offline checks use Python 3.11 or newer and Git. They verify retained measurements separately from compiler rebuilds.

~~~sh
python3 -B next/review/inventory.py
python3 -B next/tests/driver.py
python3 -B next/tools/bars.py
python3 -B review/ledger.py
python3 -B -m unittest discover -s bench/github
python3 -B -m unittest discover -s bench/fleet
python3 -B -m unittest discover -s bench/edit
python3 -B bench/github/report.py
python3 -B releases/0.4.0/verify_release.py
~~~

Read the [GCC 16.2 build instructions for amd64 and arm64](next/BUILD.md) for native testing. Use the [issue tracker](https://github.com/russkiylis/igcc/issues) for non-sensitive results.

---

# Как помочь проекту

**Если сборка замедлилась или программа ведёт себя иначе, это ценный результат.** Можно писать по-русски или по-английски. Присылай только то, что разрешено публиковать.

1. Укажи версию пакета igcc, результаты `ig++ -dumpfullversion` и той же команды для контрольного компилятора, процессор, память, тип сборки, линковщик и число потоков. Отдельно опиши чистую сборку и пересборку.
2. Сохрани вывод `IGCC_TRACE=1` и сравни со штатным GCC через `IGCC_DISABLE=1` в другом каталоге. При смене компилятора пересоздай PCH и объектные файлы.
3. Приложи флаги, ожидаемый и фактический результат, небольшой открытый пример. Для замеров нужны все попытки, их порядок и режим кэша. Сравнивать проекты CMake помогает [igcc-pilot](pilot/README.md).

Перед публикацией просмотри выдержки из [локального журнала](feedback/README.md). Убери личные пути, закрытый код, секреты и внутренние адреса. Уязвимости сообщай автору по закрытому каналу.

В изменении компилятора укажи версию GCC, функцию и проверяемую гипотезу. Сначала оцени скорость. Для удачных вариантов проверь поведение программы, диагностику и файлы. Оставь переносимый вариант для ARM и старых x86. Сценарии выше проверяют сохранённые данные, а для нативной сборки есть инструкции [для GCC 16.2 на amd64 и arm64](next/BUILD.md).
