# Where GCC spends time on the two changed objects

**One source needed 3.19 s, the other 1.24 s.** These are two serial compiles after the same Qt header edit as in the [parallel trial](RESULTS.md). Each output was compared against the compiler with cache recording enabled. [По-русски](#по-русски)

| Qt Creator 16.0.1 | `inputeventcommand.cpp` | `nodeinstanceserverinterface.cpp` |
| --- | ---: | ---: |
| GCC driver including assembler | 1,243 ms | 3,186 ms |
| Instrumented driver including assembler | 1,271 ms | 3,262 ms |
| Object size, KiB rounded down | 1,005 | 6,245 |
| GCC timer total in a separate run | 1,300 ms | 3,020 ms |
| Parsing | 1,030 ms | 1,160 ms |
| Deferred C++ work | 160 ms | 580 ms |
| Optimization and generation | 80 ms | 1,170 ms |
| Template instantiation across phases | 310 ms | 700 ms |
| Overload resolution across phases | 210 ms | 450 ms |
| Symbol output | 110 ms | 290 ms |

One diagnostic sample each on Debian x86-64, Ryzen 5 3600, Qt 6.8.2, GCC 16.2, `-O0 -g`, no PCH. These times are too sparse to rank compiler builds. Although parsing differs by only 130 ms, generation differs by 1,090 ms. Reducing time spent in the lexer alone leaves much of this work in place.

The internal timers come from **separate** compilations with `-ftime-report`. GCC rounds each to 10 ms. They exclude the external assembler, and some categories overlap. Do not add their values to the driver times or to each other. The timed pair uses `-gno-record-gcc-switches` for both control and profile to prevent the profiling flag changing the recorded compiler options in debug information. This pair and the first pair each have independent object and depfile checks. The driver times at the top use the original flags.

## Reproduce

Use the exact dependencies and source layout in the [parallel experiment](README.md#reproduce), choosing a fresh private output path.

```sh
python3 -B -Werror next/experiments/regions/featureparallel/profile_changes.py \
  /usr/lib/igcc/toolchains/16/bin/g++ /work/feature1/cxx \
  /work/regions-qt /work/qt-profile \
  --private /work/qthdr1/root --autogen /work/feature-auto1 --frozen
```

## По-русски

**Из двух файлов, чьи объекты поменялись, дольше собирался `nodeinstanceserverinterface.cpp`.** Обычная команда с ассемблером заняла 3,19 с против 1,24 с у `inputeventcommand.cpp`. Это отдельный последовательный запуск, который помогает понять [ограничение параллельной сборки](CRITICAL.md#что-ограничивает-пересборку-при-12-задачах).

По внутренним таймерам GCC разбор файлов различался всего на 0,13 с, а оптимизация и генерация кода на 1,09 с. Много времени уходит и на отложенную работу с C++. В таблице сверху приведены затраты на инстанцирование шаблонов, выбор перегрузок и выдачу символов. Эти операции пересекаются по времени с основными стадиями. Складывать все строки нельзя.

Для каждой команды есть один замер на Ryzen 5 3600 под Debian x86-64 с Qt 6.8.2, GCC 16.2 и исходными флагами `-O0 -g` без PCH. Для профиля компилировали ещё дважды, один раз с `-ftime-report`. В обеих диагностических командах отключили запись ключей в отладочную информацию, иначе дополнительный ключ может менять байты объекта. В каждой паре проверили объект и файл зависимостей. Внутренние часы GCC дают округление до 10 мс. Сравнивать сборки компилятора по столь малой серии рано.
