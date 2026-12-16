# Как воспроизвести сборку на Debian

Эти команды относятся к arm64. Для amd64 есть [отдельная инструкция](AMD64-BUILD.md) с настройками нагрузки на память и с собственными профилями.

## Исходные условия

Гостевая Debian 13 trixie arm64, GCC и G++ 14.2.0-19, тот же выпуск `gcc-14-source`. При работе из Git для тренировки и замеров нужны соответствующие записи deb-src в APT. В архив исходников включены сам GCC и исходники обучения. Для дополнительных проектов из `bench/fetch` по-прежнему нужен deb-src. На машине разработки доступны 4 vCPU и 7,7 ГиБ RAM. Для тяжёлых этапов использовался локальный диск Linux. Сборку в общих папках хоста лучше не запускать.

Выполняй команды из корня проекта на диске Linux. Для установки пакетов нужны права администратора. Для остального достаточно обычной учётной записи. Перед полным набором тестов установи также дополнительные зависимости из раздела «Проверки и замеры». Без Qt и Autoconf отдельные проверки будут пропущены. Исходники и результаты можно хранить в любом доступном каталоге с абсолютным путём без пробелов. Для нового запуска нужен свободный рабочий каталог.

```bash
sudo tools/install-build-deps
export IGCC_HOST=clang
export WORK="$PWD/build/native-gcc"
export TRAIN_SRC="$PWD/build/train-src"
export UPSTREAM="$PWD/build/upstream"
export JOBS=4
tools/build-gcc prepare
make compiler
make bolt
SOURCE_DATE_EPOCH=1797414000 make release
(cd dist && sha256sum -c igcc_0.4.0_arm64.deb.sha256)
sudo apt install ./dist/igcc_0.4.0_arm64.deb
make test
make source
```

`make compiler` последовательно выполняет три вызова `tools/build-gcc` с аргументами `instrument`, `train` и `optimize`. В начале сборки применяются патчи Debian, затем [изменение порога сборщика мусора GCC](../patches/ggc-headroom.patch) и [перенос ускорения поиска имён C++](../patches/skip-namespace.patch). Также исправляются [последняя строка диагностики](../patches/line-resume.patch), [закрытие файла PCH](../patches/pch-close.patch) и [освобождение массива макросов](../patches/pch-defns.patch). Содержимое пяти файлов после применения проверяется по [SHA-256](../patches/gcc14.sha256). Для новой версии создай пустой каталог сборки. Результат первого прохода устанавливать нельзя. Он пишет служебные счётчики на диск.

`make bolt` отдельно профилирует программы компиляции после PGO и ThinLTO, применяет BOLT к обеим. В этой VM процессу потребовалось около 6,8 ГиБ физической памяти на пике. Для выпуска `make release` упаковывает именно эти файлы и проверяет содержимое через `tools/check-package`. Цель `make deb VERSION=0.4.0~pgo` позволяет собрать базовый вариант без BOLT с отдельным номером версии.

Начиная с 0.2.0, по умолчанию сам GCC собирается с помощью Clang 19. Скрипт установки зависимостей включает `clang-19`, `llvm-19`, `lld-19` и `libclang-rt-19-dev`. Опция `-mtune=apple-m1` выбирает расписание команд при компиляции исходников самого GCC. При установке готового deb инструменты сборки LLVM не нужны.

## Что хранится в WORK

| Путь | Содержимое |
|---|---|
| `src/` | GCC с патчами Debian и заголовком distro-defaults.h |
| `instrumented/` | Дерево первого прохода после перехода к optimize |
| `host` | Компилятор для сборки GCC, clang или gcc |
| `profiles/` | Данные profraw от учебных задач, в варианте gcc используются gcda |
| `compiler.profdata` | Объединённые профили Clang |
| `probes/` | Отложенные данные временных проверок Autoconf |
| `train/` | Пример на C++20, настройки libpng и результаты обучения |
| `build/gcc/` | Кандидаты cc1 и cc1plus после успешного optimize |
| `bolt/final/` | Результаты обработки бинарников BOLT |
| `bolt/*.fdata` | Объединённые профили для BOLT |
| `*.log` | Диагностика стадий. При ошибке проверь соответствующий файл |
| `optimize.ok` | Отметка о завершении сборки обоих кандидатов |

Имена профилей кодируют путь к объектным файлам. Скрипт переносит первый каталог и создаёт второй по прежнему пути. Не меняй WORK между проходами. Если запуск прерван на optimize, при неизменных параметрах можно вызвать этот этап повторно. При смене параметров сначала сохрани прежний каталог build под другим именем и используй свежий каталог. Не меняй выполняющийся shell-скрипт на месте.

## Упаковка и исходники

Скрипт `tools/package` упаковывает два бинарника GCC без отладочной таблицы символов, вычисляет их общий ключ для ccache и собирает с ним драйвер на C. Зависимости библиотек вычисляет `dpkg-shlibdeps`. С ревизии 0.2.2-1 управляющие поля и оценку установленного размера заполняет `dpkg-gencontrol` по `packaging/control` и `packaging/changelog`. Это устраняет зависимость от размещения блоков на диске. При смене выпуска обновляй и `VERSION`, и запись в changelog. У пакета нет скриптов установки и удаления. Новые имена расположены в `/usr/bin`, необязательные стандартные имена находятся в `/usr/lib/igcc/bin`.

Для проверки повторяемости упаковки запускай `SOURCE_DATE_EPOCH=1797414000 make release` в отдельных копиях проекта с одним и тем же WORK. Проверяй через `cmp` два полученных deb. Обычный `make release` использует текущее время. Оба способа записывают результат в `dist/` с именем по версии и архитектуре. Сохрани выданные пакеты отдельно перед повторным запуском с той же версией.

`make source` создаёт архив с кодом проекта, исходниками GCC из Debian, материалами тренировки, скриптами и профилями. В распакованном архиве каталог `debian-source/` соответствует содержимому `/usr/src/gcc-14`. В `corpus/` находятся исходные пакеты обучения. Команда `tools/build-gcc prepare` применяет патчи Debian и igcc, сверяет SHA-256 файлов обучения и распаковывает их через `dpkg-source`. При работе из Git с пустым каталогом обучения вместо распаковки из архива используется `apt-get source`.

Если на машине нет ключей сопровождающих Debian, `dpkg-source` может предупредить о невозможности проверить встроенную подпись dsc. Для поставленного набора дополнительно сверены SHA-256 всех шести файлов с индексами APT. [Хеши файлов обучения](results/corpus.sha256) приложены. Внешнюю контрольную сумму всего архива следует проверять до распаковки. При независимом обучении в проверке 0.2.1 профили и контрольные суммы программ компиляции различались. У [двух сборок](VALIDATION.md#независимое-обучение-и-сборка) совпали результаты проверок на фиксированных входах.

### Независимая сборка из архива

Проверка выполняется под обычной учётной записью. Нужен доверенный архив с файлом `.sha256` рядом, уже установленные зависимости и новый каталог на диске Linux. Команда без последнего аргумента останавливается после проверки архива, сборки драйвера и подготовки кода GCC и учебных исходников. Для повторной проверки выбери другой каталог.

```bash
tools/check-source dist/igcc_0.4.0_source.tar.gz /var/tmp/igcc-second-build --rebuild
```

Полный вариант заново собирает и обучает GCC, создаёт deb и извлекает из него обе программы компиляции. BOLT повторяется, когда в архиве есть профиль BOLT и целевая архитектура совпадает с машиной сборки. Для их проверки собирается временный драйвер с путём к распакованным файлам. Интеграционные тесты запускаются без установки второй копии. Глобальные имена в PATH проверяются отдельно при установке. Архивные профили служат для анализа, повторная сборка получает свои профили. Для второй сборки в выбранном каталоге остаются `compiler/`, `training/`, `unpacked/`, `driver/` и `igcc-0.4.0/dist/` с новым deb.

### Сборка с сохранёнными профилями

Если исходники и параметры компилятора остались прежними, можно пропустить стадию инструментирования и оба прогона по учебным проектам. Для этого в распакованном архиве есть [tools/replay-profile](../tools/replay-profile). Скрипт сверяет SHA-256 профилей, применяет готовый `compiler.profdata` к исходникам GCC и обрабатывает полученные cc1 и cc1plus через BOLT с сохранёнными файлами `.fdata`. Подготовка GCC из исходников и линковка с ThinLTO остаются обязательными. Контрольные суммы берутся из `profile.sha256` и `reference.sha256` внутри архива.

Запускай команды из корня свежей распакованной копии архива после установки зависимостей. В Git нет больших файлов профилей. Скрипт проверит, что каталог WORK ещё не существует. Для изменения исходников или параметров самого GCC используй сборку с новым обучением.

```bash
export WORK="$PWD/build/profile-replay"
tools/replay-profile
SOURCE_DATE_EPOCH=1797414000 make release
```

Для точного сопоставления с выпуском нужны такие же версии инструментов, архитектура и путь к рабочему каталогу. В `.note.bolt_info` записана командная строка с абсолютным путём. Проверить её можно через `readelf -n "$WORK/bolt/final/cc1plus"`. Путь выпуска 0.3.1 — `/var/tmp/igcc-review.OavvYVnw/r031`. Для 0.2.3 использовался `/var/tmp/igcc/llvm-pgo`. Оба заняты на основной VM. Повторять именно этот путь следует в отдельной чистой системе. Сравнивай также хеши после strip в `/usr/share/doc/igcc/build-info` внутри пакета и SHA-256 самого deb.

Для 0.2.3 использовались дерево GCC и профили 0.2.2-1. С новым драйвером значение времени для упаковки составляет `1797395220`. Контрольная сумма deb для 0.2.3 равна `781aeda65b2e9b8fa6bbaa595df195212056d436d447cb8ba86e3d554a717712`. Команды в следующем блоке относятся к прежнему архиву.

В [проверке 0.2.2-1](VALIDATION.md#повторяемость-при-сохранённых-профилях) использован следующий вариант в отдельной системе, где этого каталога ещё не было. Последние две команды проверяют сборку GCC до strip и конечный пакет.

```bash
export WORK=/var/tmp/igcc/llvm-pgo
tools/replay-profile
SOURCE_DATE_EPOCH=1797387840 make release
(cd "$WORK" && sha256sum -c -) <reference.sha256
echo '4510a837ed3eb8f2175ee4fa82b47cd3c6fa327fbcbf03dd7fb106eeb3e708b0  dist/igcc_0.2.2-1_arm64.deb' | sha256sum -c -
```

## Проверки и замеры

Для версии 0.2.3 добавлена проверка сохранения таблиц OpenMP. Вызови из корня проекта на Debian с установленным пакетом. Вторая команда требует дерево GCC с исходными тестами. Проверка использует компиляцию в ассемблерный код без запуска команд SVE. Драйвер 0.2.3 использует системный GCC для всех параметров, начинающихся на `-fopenmp`.

```bash
python3 tests/integration.py --installed Contracts.test_openmp_device_metadata
python3 tests/offload.py "$WORK/src"
```

```bash
sudo apt install re2c pkg-config qtbase5-dev qt5-qmake autoconf binutils-gold lld libeigen3-dev libgtest-dev dejagnu strace clang-19
bench/fetch
mkdir -p build/results
tests/trace
CC=igcc CXX=ig++ cmake -G Ninja -S tests/cmake -B build/test-mold \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo -DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=mold \
  -DCMAKE_SHARED_LINKER_FLAGS=-fuse-ld=mold
cmake --build build/test-mold --verbose -j2
ctest --test-dir build/test-mold --no-tests=error --output-on-failure
readelf -p .comment build/test-mold/libbridge.so build/test-mold/probe
tests/upstream build/results/upstream
tests/dejagnu "$WORK/src" build/results/compat-gcc gcc compat.exp
tests/dejagnu "$WORK/src" build/results/compat-g++ g++ compat.exp
tests/dejagnu "$WORK/src" build/results/extra-gcc gcc pch.exp lto.exp
tests/dejagnu "$WORK/src" build/results/extra-g++ g++ pch.exp lto.exp
tests/dejagnu "$WORK/src" build/results/torture-gcc gcc execute.exp
tests/dejagnu "$WORK/src" build/results/torture-g++ g++ dg-torture.exp
tests/dejagnu "$WORK/src" build/results/coroutines g++ coroutines.exp coro-torture.exp
tests/dejagnu "$WORK/src" build/results/abi g++ 'dg.exp=abi/*.C'
tests/dejagnu "$WORK/src" build/results/exceptions g++ 'dg.exp=eh/*.C'
tests/dejagnu "$WORK/src" build/results/cpp20 g++ 'dg.exp=cpp2a/*.C'
tests/dejagnu "$WORK/src" build/results/cpp23 g++ 'dg.exp=cpp23/*.C'
tests/dejagnu "$WORK/src" build/results/modules g++ modules.exp
BASELINE=1 tests/dejagnu "$WORK/src" build/results/modules-gcc g++ modules.exp
python3 tests/compare_sums.py build/results/modules-gcc/g++.sum build/results/modules/g++.sum
python3 tests/differential.py build/results/diff-800.json --suite "$WORK/src/gcc/testsuite"
python3 tests/differential.py build/results/diff-3000.json --suite "$WORK/src/gcc/testsuite" --count 1500
python3 bench/phases.py build/results/debian-phases.json
python3 bench/components.py build/results/components.json --rounds 9
python3 bench/components.py build/results/startup.json --startup-only --rounds 11
python3 bench/suite.py build/results/installed.json --frontends --rounds 9
python3 bench/ggc.py build/results/eigen.json --installed --rounds 7
python3 bench/cli.py build/results/cli.json
python3 bench/oneshot.py build/results/oneshot.json --rounds 7
python3 bench/qcustomplot.py build/results/qcustomplot.json --rounds 5 --check-debug
python3 bench/suite.py build/results/projects.json --projects zlib fmtlib ninja-build --rounds 5 --with-compiler
python3 bench/iteration.py build/results/iteration.json --rounds 5 --extended
python3 bench/suite.py build/results/projects-release.json --projects zlib fmtlib ninja-build --config Release --rounds 5 --with-compiler
python3 bench/suite.py build/results/projects-debug.json --projects zlib fmtlib ninja-build --config Debug --rounds 5 --with-compiler
python3 bench/suite.py build/results/release-repeat.json --projects zlib fmtlib ninja-build --config Release --rounds 12 --with-compiler --verify-controls
```

Каталог исходников для измерений задаёт `UPSTREAM`, по умолчанию `/var/tmp/igcc/upstream`. В нём ожидается по одной версии zlib, fmtlib, ninja-build и qcustomplot. Для тренировки берутся другие исходники. Для расширенного теста запуска с `--startup-only` нужен также `clang-19`. Не запускай параллельно с сериями сборку компилятора. Время основной команды измеряет Python через монотонные часы, в JSON записываются все повторы.

Для полных сборок ключ `--with-compiler` добавляет измерение установленного драйвера и его приложений GCC с выключенными кешем, автоматической сменой линковщика и добавлением `-pipe`. В `bench/iteration.py` ключ `--extended` добавляет контроль с одним mold и изменение общего заголовка. В JSON сохраняются имена пересобранных объектов и изменения счётчиков кеша на каждой стадии. Если при повторах меняется число объектов или попаданий, скрипт завершится с ошибкой.

Ключ `--verify-controls` добавляет две отдельные сборки после завершения замеров каждого проекта. Для сверки команд используются `ninja -v` и `IGCC_TRACE=1`. Скрипт убирает номера завершённых заданий, заменяет путь временного каталога на `$ROOT`, сортирует строки обращений к igcc и ig++ и считает их SHA-256. В JSON также сохраняются решения драйвера с числом повторов. Основная сводка по девяти сочетаниям проекта и конфигурации использует только первые серии из пяти повторов.

`make test-driver` проверяет локально собранный драйвер. Если приватные программы компиляции ещё не установлены, GCC найдёт штатные. Поэтому выпуск проверяется отдельно через `make test`, где проверяется путь к новым исполняемым файлам и отличие от системных бинарников.

`tests/differential.py` берёт фиксированную выборку из gcc.c-torture и g++.dg, сравнивает коды возврата, stdout, stderr и SHA-256 объектных файлов при фиксированных параметрах. Программы из выборки не запускаются. Директивы DejaGNU не интерпретируются. Это проверка эквивалентности поведения двух компиляторов на выбранных входах. Количество одинаковых отказов выделяется отдельно.

`tests/dejagnu` запускает [наборы GCC через DejaGNU](https://gcc.gnu.org/install/test.html) из установленного пакета исходников. Для [проверки совместимости](https://gcc.gnu.org/onlinedocs/gccint/compat-Testing.html) исполняемые программы собираются из отдельных файлов штатным и изменённым GCC в разных сочетаниях. Файлы для запуска `runtest` формируются по образцу `contrib/test_installed` из GCC 14.2. Каждому запуску нужен отдельный новый каталог логов. Чтобы проверить исходное поведение двух одинаковых системных компиляторов, добавь к вызову переменную окружения `BASELINE=1`. Для выполнения тестов с запуском полученных программ используй обычную учётную запись.

При любом FAIL команда `tests/dejagnu` возвращает ненулевой код. В частности, этот исход возможен у обоих компиляторов на `modules.exp`. Запускай проверку каждого варианта отдельно и сохрани оба полных `.sum`. Скрипт `tests/compare_sums.py` сопоставляет строки с результатами вместе с их кратностью, порядок строк не важен. Его нулевой код означает совпадение записей. Наличие FAIL и XFAIL следует смотреть отдельно. В репозиторий попадают сокращённые сводки, для скрипта нужны полные результаты запусков DejaGNU.

## Дополнительные эксперименты

```bash
sudo apt install libjemalloc2 libmimalloc3 libtcmalloc-minimal4t64
python3 bench/suite.py build/results/candidates.json --frontends --rounds 7 \
  --candidate "PGO=$WORK/build/gcc" --candidate "BOLT=$WORK/bolt/final"
python3 bench/tuning.py build/results/tuning.json --pipe --ninja --allocators
```

BOLT требует неочищенные бинарники, таблицу символов и релокации. Его результаты находятся отдельно от базового прохода. Для выбора другого проверенного каталога с двумя программами при упаковке предусмотрен параметр окружения `IGCC_BINARIES`. Изменение отпечатка бинарников меняет пространство имён кеша. Пробные подстановки аллокаторов применяются только внутри тестового процесса.

## Как сравнивать разные сборки самого GCC

Тесты с `--candidate` запускают один и тот же драйвер Debian. Для каждого варианта создаются ссылки на cc1, cc1plus и системный g++-mapper-server в отдельном временном каталоге. Остальные программы нового дерева GCC в путь поиска не добавляются. В режиме проектов сохраняются один каталог сборки, один комплект флагов и штатный линковщик. Скрипт сверяет SHA-256 объектных файлов проекта после каждого прогона. Подготовка, проверка и подсчёт хешей выполняются вне таймера.

```bash
python3 bench/suite.py build/results/compare.json --frontends --eigen \
  --projects zlib fmtlib ninja-build --rounds 5 \
  --candidate "PGO=$WORK/build/gcc" --candidate "BOLT=$WORK/bolt/final"
```

Для сравнения с вариантом 0.1.x, построенным самим GCC с PGO и полным LTO, используй отдельный каталог. Профили GNU и LLVM несовместимы. Проверку бинарников из разных каталогов можно провести без установки промежуточных пакетов.

```bash
export LLVM_WORK="$WORK"
export IGCC_HOST=gcc
export WORK="$PWD/build/gnu-pgo"
make compiler
make bolt
python3 bench/suite.py build/results/host-files.json --frontends --eigen --rounds 7 \
  --candidate "GCC+BOLT=$WORK/bolt/final" --candidate "Clang=$LLVM_WORK/build/gcc" \
  --candidate "Clang+BOLT=$LLVM_WORK/bolt/final"
python3 bench/suite.py build/results/host-projects.json --projects zlib fmtlib ninja-build --rounds 5 \
  --candidate "GCC+BOLT=$WORK/bolt/final" --candidate "Clang=$LLVM_WORK/build/gcc" \
  --candidate "Clang+BOLT=$LLVM_WORK/bolt/final"
```

## Эксперимент с lto1

Это отдельная стадия исследования. Драйвер 0.3.1 использует lto1 из системного GCC 14. Устанавливать экспериментальные файлы в `/usr` для измерений не требуется. Нужна предварительная полная сборка GCC через Clang 19 с обучением, чтобы в рабочем каталоге сохранился `instrumented/gcc/lto1`. У варианта `tools/replay-profile` такого файла нет. Укажи WORK, TRAIN_SRC и UPSTREAM из начала документа. Если перед этим собирался вариант на GCC, верни путь к дереву Clang.

```bash
export IGCC_HOST=clang
export WORK="$PWD/build/native-gcc"
tools/build-lto
LTO_BINARY="$WORK/native-lto/build/gcc/lto1" \
  LTO_OUT="$WORK/native-lto/bolt-lto" tools/bolt-lto
for project in ninja-build zlib
do
    python3 bench/lto.py "build/results/lto-$project.json" --project "$project" --rounds 9 \
        --candidate "Clang-host=$WORK/build/gcc/lto1" \
        --candidate "LTO-PGO=$WORK/native-lto/build/gcc/lto1" \
        --candidate "LTO-PGO+BOLT=$WORK/native-lto/bolt-lto/final/lto1"
done
```

[tools/train-lto](../tools/train-lto) собирает объекты libpng и JsonCpp системными компиляторами и компонует библиотеки с инструментированным lto1. [tools/build-lto](../tools/build-lto) хранит собственный профиль LLVM и отдельное дерево сборки в `native-lto/`. [tools/bolt-lto](../tools/bolt-lto) получает отдельный профиль для перестановки блоков. Оба каталога результатов должны быть новыми, эти скрипты не перезаписывают предыдущие опыты. Для воспроизведения ранней пробы BOLT с профилем cc1 и cc1plus запусти `tools/bolt-lto` без дополнительных переменных. Бинарник окажется в `$WORK/bolt-lto/final/lto1`.

Быстрый вариант проверки для системного lto1 и установленного igcc — вызвать [bench/lto.py](../bench/lto.py) без `--candidate`. В начале теста для каждого варианта выполняется отдельная трассировка execve. Проверяются запуски lto1, число фаз и хеш исполняемого файла компилятора. В измеряемых вызовах трассировка отключена.

## Графики и замер своего проекта

Универсальный тест своего проекта описан в [README](../README.md). В нём CMake конфигурируется заново для каждого прогона. Файловый кеш ядра Linux не очищается. Можно использовать `--rounds 1` для проверки команд, для содержательных выводов нужно несколько повторов.

```bash
python3 bench/cmake_project.py ~/my-project build/comparison.json \
    --config RelWithDebInfo -j4 --rounds 5 --test
python3 bench/report.py build/comparison.html build/comparison.json
python3 bench/report.py dist/igcc_0.2.2-1_report.html
python3 bench/release_tables.py
python3 tests/results.py
```

Если ты уже используешь mold, можешь сравнить оба компилятора с одним и тем же линковщиком. Запусти из корня проекта с установленным пакетом. Для проекта без целей CTest убери `--test`.

```bash
python3 bench/cmake_project.py ~/my-project build/mold.json \
    --compare-mold --test --rounds 5 --config RelWithDebInfo -j4
python3 bench/report.py build/mold.html build/mold.json
```

К четырём обычным вариантам добавляются GCC и igcc с [CMAKE_LINKER_TYPE=MOLD](https://cmake.org/cmake/help/v3.31/variable/CMAKE_LINKER_TYPE.html). Для этой пары отключены встроенный кеш и автоматический `-pipe` igcc. CMake 3.29 или новее нужен для выбора линковщика. Нужна хотя бы одна программа или динамическая библиотека C или C++ с сохранённой секцией `.comment` в каталоге сборки. При наличии только статической библиотеки компоновщик не вызывается. Сценарий рассчитан на проект, в котором mold ещё не зафиксирован флагами, настройками целей или системными ссылками. Запускай тест на копии с обычными настройками линковщика.

Список выходных файлов получен через [CMake File API](https://cmake.org/cmake/help/v3.31/manual/cmake-file-api.7.html). После каждой сборки скрипт сверяет набор целей и ищет метку mold через `readelf`. Он проверяет её наличие в двух вариантах с явным mold и отсутствие у базового GCC и igcc с выключенными ускорениями драйвера. При автоматическом выборе igcc может обработать разные цели по-разному. Обнаруженные метки записываются в поле `mold_targets`. Проверка идёт после остановки таймера. Тест завершается с ошибкой, если нужное сравнение подтвердить не получилось.

Для серии Ninja в отчёте использовался отдельный каталог с исходниками версии 1.12.1 из Debian. Для воспроизведения укажи `$UPSTREAM/ninja-build-1.12.1` в качестве проекта. Цель ninja собирается с отключёнными тестами. Это проверка компоновки, запуск тестов самого Ninja проведён отдельно через `tests/upstream`.

```bash
python3 bench/cmake_project.py "$UPSTREAM/ninja-build-1.12.1" build/results/comparison-mold.json \
    -j4 --config RelWithDebInfo --rounds 5 --target ninja -DBUILD_TESTING=OFF --compare-mold
```

Команда `python3 tests/cmake_benchmark.py` проверяет оба режима на [проекте CMake](../tests/cmake/), в том числе ошибки при выборе одной статической библиотеки, конфликтующих флагах и уже включённом mold. Для проверки нужны установленные igcc, CMake, Ninja и зависимости пакета.

Версию исторической серии фиксирует `MEASURED_VERSION` в `bench/report.py`. Это сохраняет связь результатов с конкретным пакетом при обновлениях драйвера. Без списка JSON скрипт `bench/report.py` берёт из `docs/results/0.2.2-1/` девять основных серий установленного выпуска, дополнительную серию Release с проверкой команд, сравнение компиляторов с одним и тем же mold и два сравнения с экспериментальными версиями lto1. Он проверяет версию, сопоставляет идентификаторы сборки, заново вычисляет медианы по сырым значениям и проверяет их соответствие таблицам. В конце отчёта приведены отдельные эксперименты по выбору варианта GCC, линковщика и языка драйвера. Их исходные файлы находятся в `docs/results/`. В этих последних экспериментах драйвер igcc не участвовал.

Файл HTML работает локально без сервера, внешних ресурсов и JavaScript. Ссылки ведут к отдельным разделам, флажок над первой диаграммой открывает все времена в миллисекундах. Сгенерировать отчёт по готовым данным можно и на macOS. Чтобы увидеть собственные замеры, передай имена их файлов после имени HTML. Например, `python3 bench/report.py build/projects.html build/results/projects*.json`.

Скрипт `python3 bench/release_tables.py` печатает строки таблиц Markdown по исходным JSON. Для девяти полных сборок он также пересчитывает результат по парным отношениям времени и по очереди исключает из выборки каждый проект. Строки и HTML используют общее форматирование и правила проверки медиан. Команда `python3 tests/results.py` сопоставляет таблицы с опубликованными цифрами, сверяет расписание замеров, счётчики кеша, хеши двух выборок примеров, записи DejaGNU и формирование HTML. Проверяются также результаты установки в чистой системе и контрольные суммы при повторной упаковке. Для этого достаточно Python 3.10 или новее со стандартной библиотекой. Чтобы заново запустить сам GCC, используй команды из раздела «Проверки и замеры».

## Установка deb в чистую Debian

Для проверки зависимостей deb использовалась отдельная минимальная система, созданная `mmdebstrap` на Debian 13 arm64. Нужны доступ к репозиторию Debian и место под две копии системы. Тест предназначен для доверенного пакета и базового каталога. Команда `tests/minbase` использует chroot и монтирует proc во временном пространстве имён. Все установки и удаление тестируемого пакета выполняются в копии системы.

```bash
sudo apt install mmdebstrap
lab=$(sudo mktemp -d /var/tmp/igcc-minimal.XXXXXXXX)
sudo mmdebstrap --variant=minbase --mode=root --format=directory --architectures=arm64 \
  --skip=cleanup/apt/lists --aptopt='Acquire::Retries "3"' --aptopt='Acquire::Languages "none"' \
  trixie "$lab/root" http://deb.debian.org/debian
sudo tests/minbase "$lab/root" "$lab/trial" dist/igcc_0.4.0_arm64.deb
```

Каталог `trial` должен быть новым. Сначала проверяется установка только deb и его обязательных зависимостей, затем доустанавливаются CMake и Ninja. При повторении теста укажи новый каталог вместо trial. Для отладки после завершения оба дерева остаются на диске.

## Пакетный запуск тестов GCC

Для двенадцати групп выше есть [общая команда](../tests/selected.py). Если под Linux всего четыре виртуальных ядра, можно выполнять до трёх независимых наборов одновременно. На машине с небольшим объёмом памяти уменьши значение `-j`. Для сравнения модулей с G++ используй те же исходники, системные заголовки и окружение.

```bash
python3 tests/selected.py "$WORK/src" build/results/selected -j3
python3 tests/selected.py "$WORK/src" build/results/system --baseline -j3
python3 tests/compare_runs.py build/results/system build/results/selected build/results/records
python3 tests/compare_sums.py build/results/system/modules/g++.sum build/results/selected/modules/g++.sum
```

Каждый запуск сохраняет полные журналы в подкаталогах и краткие сводки рядом с ними. Код возврата ненулевой, если хотя бы одна группа завершилась с ошибкой. На этой VM такое поведение ожидается у обеих команд для `modules`. Для отдельной проверки поиска программ драйвером доступна команда `python3 tests/integration.py --installed Contracts.test_driver_prefix_with_shadowed_path`.

Вызов [compare_runs.py](../tests/compare_runs.py) сравнивает все группы и создаёт два файла `.tsv.gz`. В каждой строке до первого знака табуляции стоит имя группы, далее хранится исходная запись результата. Порядок записей и повторяющиеся строки сохраняются. Для сравнения порядок не важен, кратность каждой записи учитывается. Дата запуска и системное имя пользователя в эти файлы не входят. Чтобы ограничиться одной группой в новом каталоге, передай `--group modules` в каждый вызов selected.py и используй для сравнения только compare_sums.py.
