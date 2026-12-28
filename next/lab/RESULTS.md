# Sharing parsed headers in a clean Qt Creator target

**A clean build of sdktool took 10.34 s with sharing, 14.17 s with published igcc and 21.60 s with an unmodified GCC 16.2 C++ engine.** All three built identical executables. The 2.09× result applies to this one utility with 25 object files. It does not predict a full Qt Creator build.

[Try the lab on your project](README.md) · [Measurements](results/) · [How the compiler changes work](../experiments/nested/) · [По-русски ↓](#по-русски)

![Clean sdktool build times with GCC, igcc and Clang](sdktool-en.svg)

## How much did sharing itself save?

| Comparison for the same application | Time saved | Ratio of medians |
|---|---:|---:|
| GCC 16.2 → lab with sharing | 11.25 s | 2.09× |
| igcc 0.5.0 exp2 → lab with sharing | 3.83 s | 1.37× |
| Same lab engine with sharing off → on | 4.95 s | 1.48× |

**The last row isolates the effect of sharing, including the launcher.** With sharing off, the experimental engine took 15.30 s, 8% longer than exp2. Keep the regular compiler for everyday builds. The `igcc-lab` package can inspect a compilation database and measure selected groups in temporary files. The application test uses a [dedicated CMake launcher](../experiments/nested/sdktool.py) in the repository. Installing the package does not enable this launcher in an IDE.

### What ran

- [Qt Creator 16.0.1 sdktool](https://github.com/qt-creator/qt-creator/tree/v16.0.1/src/tools/sdktool), Debian 13 amd64, Ryzen 5 3600, two CPU threads, Qt 6.8.2, C++20, `-O0 -g0`, Ninja `-j2` and mold. Each run used an empty build directory and no precompiled headers, unity build, cached objects or existing compiler process. The operating system could cache file reads.
- A fresh CMake configuration before each timer. The time includes the build, two compiler sessions when sharing, their shutdown, and linking. Verification ran afterwards. Seventeen sources shared work through `operation.h`. Eight other commands, including the two AUTOMOC objects, compiled normally.
- The four GCC 16.2 variants used the same driver, headers, libraries and normalized CMake flags. The unmodified [GNU control](../tools/vanilla) used its own `cc1plus` built with Debian GCC 14 at `-O2`. The lab compiler uses the exp2 profiles, ThinLTO and BOLT. The measured 2.09× includes these existing compiler optimizations.
- [Four runs per variant](results/app.json.gz) with balanced order. Every variant appeared in each position once. All 25 object files, Ninja dependency lists, the static library, executable and `--help` output matched across all 16 runs. The smoke test only covers startup and usage text.
- [Two additional runs each](results/additional.json.gz) with Debian GCC 14.2 and Clang 19.1.7, reversing their order. Each produced consistent results across its own runs. Different compiler versions can generate different code. This is a separate timing comparison.

### What the downloadable tool measured

The [Qt Creator plan](../../releases/0.4.0/github/plans/ide-gcc/) contained 3,374 commands. The scanner accepted 2,930 and found 225 disjoint groups covering 956 sources. Counting one initial parse per group gives **at most 731 repeated prefixes** in this scan. Neither their cost nor the schedule of a real build follows from this number.

| Sample | Files | Separate | Shared | Ratio | First parse | Parent RSS¹ |
|---|---:|---:|---:|---:|---:|---:|
| sdktool | 17 | 21.180 s | 8.095 s | 2.62× | 873 ms | 267 MiB |
| Utils | 8 | 10.744 s | 9.494 s | 1.13× | 197 ms | 81 MiB |
| C++ library | 8 | 6.017 s | 4.758 s | 1.26× | 197 ms | 81 MiB |
| Lua support | 4 | 23.160 s | 19.945 s | 1.16× | 1,330 ms | 374 MiB |

¹ Highest recorded parent RSS across the two trials. Each entry is a serial replay of a selected group with the same lab engine, including setup and assembly. Two pairs in alternating order. No link or project scheduling here. All [37 objects, raw depfiles and diagnostics](results/creator.json.gz) matched exp2. There were no retries. The first parse can be expensive and leave little benefit for small groups.

### Repeat or audit

Use Python 3.11 or newer from the repository root. The first three commands check the scanner, recorded results and graphs offline. The fourth checks the two downloaded packages of binary and source material with their `.sha256` files in the same directory. Use the public filenames.

```sh
python3 -B next/lab/test_plan.py
python3 -B next/lab/verify_lab.py
python3 -B next/lab/bars.py
python3 -B next/lab/artifacts.py /path/to/downloads
```

To repeat the Linux timings, use an isolated Debian 13 amd64 environment with both [packages](README.md) installed, CMake, Ninja, mold, Qt 6 development tools, Clang 19, G++ 14 and the pinned [source archive](../review/prefixes.py). The `--plain` directory must contain the exact GCC control listed in [build_app.py](build_app.py). The scripts reject a different engine. These are research scripts with fixed inputs. Run them from a disposable copy of this repository.

```sh
python3 -B next/lab/creator.py "$ARCHIVE" creator.json \
  --lab /usr/bin/igcc-lab --pairs 2 --groups sdk utils cpp lua --system-gcc
python3 -B next/lab/build_app.py "$ARCHIVE" app.json --plain "$PLAIN"
python3 -B next/lab/build_app.py "$ARCHIVE" additional.json --other
```

[Compiler identities and hashes](results/identity.json) tie these reports to the measured binary. [Boundary tests](boundaries.py) cover 32 C++ configurations including aliases and the default, invalid inputs, rejection and recovery at four optimization/debug settings. [Three further probes](verify_lab.py) exercise a single source, switching sources, and switching inside a header. Matches in this corpus do not guarantee correctness on arbitrary projects. Modules, debug data for cross-file sharing and changing headers still need work.

# По-русски

**Чистая сборка sdktool заняла 10,34 с с общим разбором заголовков, 14,17 с на выпущенном igcc и 21,60 с на обычном движке GCC 16.2.** Исполняемые файлы совпали побайтно. Ускорение в 2,09 раза измерено на одной утилите из 25 объектов. Время полной сборки Qt Creator с этой техникой пока неизвестно.

[Попробовать у себя](README.md#igcc-lab-для-debian-13-amd64) · [Исходные замеры](results/) · [Как изменили компилятор](../experiments/nested/)

![Время чистой сборки sdktool на GCC, igcc и Clang](sdktool-ru.svg)

## Что дал именно общий разбор

| С чем сравниваем опытную сборку | Сколько сэкономили | Ускорение |
|---|---:|---:|
| Обычный GCC 16.2 | 11,25 с | 2,09× |
| Выпущенный igcc 0.5.0 exp2 | 3,83 с | 1,37× |
| Тот же опытный компилятор с раздельным разбором | 4,95 с | 1,48× |

**Последняя строка показывает эффект от общего разбора вместе с затратами на его запуск.** При раздельной компиляции опытная версия затратила 15,30 с, примерно на 8% больше exp2. Для обычной разработки пока оставь базовый igcc. Пакет `igcc-lab` читает базу команд и сравнивает сборку выбранных групп во временной папке. Для теста целого приложения мы использовали [специальную обвязку CMake](../experiments/nested/sdktool.py) из репозитория. Установка пакета сама по себе не ускорит сборку из IDE.

### Условия замера

- [sdktool из Qt Creator 16.0.1](https://github.com/qt-creator/qt-creator/tree/v16.0.1/src/tools/sdktool), Debian 13 amd64, Ryzen 5 3600, два процессорных потока, Qt 6.8.2, C++20, `-O0 -g0`, Ninja `-j2` и mold. Для каждого запуска создавалась пустая папка сборки. Без готовых процессов компилятора, PCH, unity и кеша объектов. Файловый кеш ОС не очищали.
- Каждый раз заново настраивали CMake до старта таймера. Время включает сборку, запуск и остановку двух сеансов общего разбора и линковку. Сверку проводили потом. Для 17 исходников повторно использовали разбор через `operation.h`. Остальные восемь объектов, включая два от AUTOMOC, собирались обычным способом.
- У четырёх вариантов GCC 16.2 одинаковые драйвер, заголовки, библиотеки и флаги CMake после нормализации путей. В качестве [контроля](../tools/vanilla) использовали неизменённый GNU `cc1plus`, собранный Debian GCC 14 с `-O2`. У опытной версии есть профили exp2, ThinLTO и BOLT. Их вклад тоже входит в 2,09×.
- [По четыре запуска](results/app.json.gz) на вариант. Каждый побывал первым, вторым, третьим и четвёртым. Во всех 16 сборках совпали 25 объектов, списки зависимостей Ninja, статическая библиотека, исполняемый файл и его вывод с `--help`. Из поведения программы проверяли только запуск и справку.
- [Ещё по два запуска](results/additional.json.gz) на Debian GCC 14.2 и Clang 19.1.7, второй раз в обратном порядке. Для каждого компилятора сравнили его собственные повторы. У разных версий машинный код может различаться. Эти результаты вынесены отдельно.

### Что можно измерить скачанным пакетом

В [плане сборки Qt Creator](../../releases/0.4.0/github/plans/ide-gcc/) было 3 374 команды. Сканер смог разобрать 2 930. Нашлось 225 непересекающихся групп на 956 файлов. После первого разбора каждой группы остаётся **до 731 потенциального повтора**. Чтобы оценить экономию в секундах, нужно знать стоимость каждого разбора и порядок запуска команд.

| Набор | Файлов | Раздельно | Совместно | Ускорение | Первый разбор | Память¹ |
|---|---:|---:|---:|---:|---:|---:|
| sdktool | 17 | 21,180 с | 8,095 с | 2,62× | 873 мс | 267 МиБ |
| Utils | 8 | 10,744 с | 9,494 с | 1,13× | 197 мс | 81 МиБ |
| Библиотека C++ | 8 | 6,017 с | 4,758 с | 1,26× | 197 мс | 81 МиБ |
| Поддержка Lua | 4 | 23,160 с | 19,945 с | 1,16× | 1 330 мс | 374 МиБ |

¹ Максимальный RSS родительского процесса из двух замеров. В таблице медианы двух пар в разном порядке, один поток. Учитывается первый разбор и ассемблирование. Здесь нет линковки и планирования сборки всего проекта. У всех [37 файлов](results/creator.json.gz) объекты, зависимости и сообщения совпали побайтно с exp2. Повторных запусков после отказа не потребовалось. Даже дорогой заголовок может дать скромный выигрыш в маленькой группе.

### Как проверить

[Команды выше](#repeat-or-audit) запускаются из корня репозитория с Python 3.11 или новее. Первые три проверяют сканер, результаты и диаграммы без сети. Четвёртая сверяет скачанные `.deb` и архив исходников вместе с обоими файлами `.sha256`. Для замеров нужен отдельный Debian 13 amd64 с двумя [пакетами](README.md), Qt 6, CMake, Ninja, mold, Clang 19 и G++ 14. `ARCHIVE` указывает на [архив Qt Creator](../review/prefixes.py), `PLAIN` на каталог с точным контрольным `cc1plus` из [build_app.py](build_app.py).

[Хеши компиляторов и отчётов](results/identity.json) связывают результаты с конкретной сборкой. [Тесты границ](boundaries.py) проверяют 32 режима C++, включая старые имена флагов и режим по умолчанию, ошибочные программы и восстановление после отказов на четырёх наборах флагов. [Дополнительные проверки](verify_lab.py) охватывают один исходник, переключение файлов и остановку внутри заголовка. Совпадение на этом наборе не гарантирует совместимость с любым проектом. Модули, отладочная информация при смене исходника и правки заголовков требуют дальнейшей работы.
