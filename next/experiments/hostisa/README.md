# Use a newer instruction set to build GCC itself

**The v3 compiler took 0.39% longer by median before BOLT.** It won only two of 72 pairs in the nine original tasks. With the shared layout profile, elapsed time rose 4.40%. These results give no reason to raise the minimum CPU requirement of the Debian package. [По-русски](#по-русски) · [Reports](results/) · [Method and column definitions](../README.md)

| Study | Trial / base | Paired | CPU | Sum | Omit one input | Pair wins | Task wins |
|---|---|---:|---:|---:|---:|---:|---:|
| `hostisa` | wide / generic | +0.39% | +0.38% | +0.39% | +0.38% … +0.41% | 2/72 | 0/9 |
| `hostisa` | wide_bolt / generic_bolt | +4.40% | +4.39% | +4.31% | +4.25% … +4.38% | 0/72 | 0/9 |
| `hostisa` -O2 | wide / generic | +0.29% | +0.27% | +0.29% | +0.24% … +0.34% | 1/16 | 0/4 |
| `hostisa` -O2 | wide_bolt / generic_bolt | +4.24% | +4.03% | +4.04% | +3.92% … +4.24% | 0/16 | 0/4 |

The private [build recipe](host) selects `-march=x86-64-v3 -mtune=generic` for the compiler executable. It checks support on the host before building. We compare both host baselines before and after the same post-link layout optimization. All four use the same GNU driver, headers and target flags.

The [target test](target.py) compares predefined macros across 28 spellings of C++ language modes and four CPU selections. For each CPU selection it compiles and runs a vectorizable program. An entire v3 compiler cannot safely launch on hardware below that baseline. The general amd64 package retains its existing runtime selection of specific scanner functions.

The source build ran with 12 jobs. GCC embeds linker job counts in `checksum-options`, so we regenerated this file and repeated the final link with the same two-worker settings as the control. The [runner](time_isa.py) requires the full flags and build script to match after changing only the host architecture. Timing used the same two logical CPUs for both compilers, one invocation at a time. The target checks covered default flags, x86-64, v3 and v3 with AVX disabled. All four compilers agreed on each set of 112 macro listings, program bytes, object files, dependencies and execution outcomes.

The previous BOLT profile is a poor fit for the v3 compiler. [BOLT flagged 2,805 functions carrying 79.6% of the profile samples](results/layout.txt). The larger slowdown after layout includes this mismatch. Use the first row of each pair for the pre-BOLT comparison. Instrumenting the v3 binary for a fresh profile timed out twice. Its performance with an individually trained profile remains unknown.

## По-русски

Для нового профиля дважды пытались собрать счётчики на v3. Оба запуска вышли за отведённое время. Скорость v3 с собственным профилем пока неизвестна.

**Сборка самого GCC для более новых x86**

**До BOLT компилятор под v3 работал на 0,39% дольше по медиане.** В девяти исходных задачах он выиграл 2 из 72 пар. Со старым профилем BOLT отставание выросло до 4,40%. Повышать требования пакета к процессору по этим данным невыгодно. [Методика и названия столбцов](../README.md#по-русски) · [Замеры](results/)

| Опыт | Вариант / база | Пары | CPU | Сумма | Без одного входа | Выиграно пар | Выиграно задач |
|---|---|---:|---:|---:|---:|---:|---:|
| `hostisa` | wide / generic | +0,39% | +0,38% | +0,39% | +0,38% … +0,41% | 2/72 | 0/9 |
| `hostisa` | wide_bolt / generic_bolt | +4,40% | +4,39% | +4,31% | +4,25% … +4,38% | 0/72 | 0/9 |
| `hostisa` -O2 | wide / generic | +0,29% | +0,27% | +0,29% | +0,24% … +0,34% | 1/16 | 0/4 |
| `hostisa` -O2 | wide_bolt / generic_bolt | +4,24% | +4,03% | +4,04% | +3,92% … +4,24% | 0/16 | 0/4 |

В [отдельной сборке](host) для исполняемого файла компилятора выбрали `-march=x86-64-v3 -mtune=generic`. Перед сборкой проверяем поддержку процессором. Сравниваем обе версии до и после оптимизации расположения кода. Все четыре используют один драйвер GNU, одинаковые заголовки и параметры для кода пользователя.

[Проверка целевой архитектуры](target.py) сверяет предопределённые макросы в 28 вариантах записи стандарта C++ с четырьмя наборами параметров процессора. В каждом режиме компилируется и запускается маленькая программа с циклом, пригодным для векторизации. Компилятор, целиком собранный под v3, требует поддержки этого уровня процессором. В обычном пакете amd64 сохраняется выбор отдельных функций сканирования во время работы.

Исходники компилятора собирали на 12 потоках. Число потоков линковщика попадает в `checksum-options`. Для сравнения заново создали этот файл и повторили линковку на двух потоках, как у контрольной версии. [Проверка](time_isa.py) допускает в рецепте и итоговых параметрах только изменение архитектуры самого компилятора. Замеры шли на тех же двух логических ядрах, по одной компиляции. Проверили параметры по умолчанию, x86-64, v3 и v3 с отключённым AVX. У четырёх вариантов совпали по 112 наборов макросов, файлы программ, объекты, зависимости и результаты выполнения.

[Предупреждение BOLT](results/layout.txt) касается 2 805 функций, на которые пришлось 79,6% замеров старого профиля. За разницу после BOLT отвечает в том числе несовпадение профиля с новым машинным кодом. Меньше всего от этого зависит первая строка каждой пары.

~~~sh
python3 -B test_isa.py
python3 -B verify_isa.py
python3 -B ../paired.py --check hostisa
~~~
