# Как воспроизвести сборку на Debian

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
SOURCE_DATE_EPOCH=1797384470 make release
(cd dist && sha256sum -c igcc_0.2.2_arm64.deb.sha256)
sudo apt install ./dist/igcc_0.2.2_arm64.deb
make test
make source
```

`make compiler` последовательно выполняет три вызова `tools/build-gcc` с аргументами `instrument`, `train` и `optimize`. В начале сборки применяются патчи Debian, затем [изменение порога сборщика мусора GCC](../patches/ggc-headroom.patch). Результат первого прохода устанавливать нельзя. Он пишет служебные счётчики на диск.

`make bolt` отдельно профилирует программы компиляции после PGO и ThinLTO, применяет BOLT к обеим. В этой VM процессу потребовалось около 6,8 ГиБ физической памяти на пике. Для выпуска `make release` упаковывает именно эти файлы и проверяет содержимое через `tools/check-package`. Цель `make deb VERSION=0.2.2~pgo` позволяет собрать базовый вариант без BOLT с отдельным номером версии.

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

Скрипт `tools/package` упаковывает два бинарника GCC без отладочной таблицы символов, вычисляет их общий ключ для ccache и собирает с ним драйвер на C. Зависимости библиотек вычисляет `dpkg-shlibdeps`. У пакета нет скриптов установки и удаления. Новые имена расположены в `/usr/bin`, необязательные стандартные имена находятся в `/usr/lib/igcc/bin`.

Для проверки повторяемости упаковки запускай `SOURCE_DATE_EPOCH=1797384470 make release` в отдельных копиях проекта с одним и тем же WORK. Проверяй через `cmp` два полученных deb. Обычный `make release` использует текущее время. Оба способа записывают результат в `dist/` с именем по версии и архитектуре. Сохрани выданные пакеты отдельно перед повторным запуском с той же версией.

`make source` создаёт архив с кодом проекта, исходниками GCC из Debian, материалами тренировки, скриптами и профилями. В распакованном архиве каталог `debian-source/` соответствует содержимому `/usr/src/gcc-14`. В `corpus/` находятся исходные пакеты обучения. Команда `tools/build-gcc prepare` применяет патчи Debian и igcc, сверяет SHA-256 файлов обучения и распаковывает их через `dpkg-source`. При работе из Git с пустым каталогом обучения вместо распаковки из архива используется `apt-get source`.

Если на машине нет ключей сопровождающих Debian, `dpkg-source` может предупредить о невозможности проверить встроенную подпись dsc. Для поставленного набора дополнительно сверены SHA-256 всех шести файлов с индексами APT. [Хеши файлов обучения](results/corpus.sha256) приложены. Внешнюю контрольную сумму всего архива следует проверять до распаковки. При независимом обучении в проверке 0.2.1 профили и контрольные суммы программ компиляции различались. У [двух сборок](VALIDATION.md#независимое-обучение-и-сборка) совпали результаты проверок на фиксированных входах.

### Независимая сборка из архива

Проверка выполняется под обычной учётной записью. Нужен доверенный архив с файлом `.sha256` рядом, уже установленные зависимости и новый каталог на диске Linux. Команда без последнего аргумента останавливается после проверки архива, сборки драйвера и подготовки кода GCC и учебных исходников. Для повторной проверки выбери другой каталог.

```bash
tools/check-source dist/igcc_0.2.2_source.tar.gz /var/tmp/igcc-second-build --rebuild
```

Полный вариант заново собирает и обучает GCC, повторяет BOLT, создаёт deb и извлекает из него обе программы компиляции. Для их проверки собирается временный драйвер с путём к распакованным файлам. Интеграционные тесты запускаются без установки второй копии. Глобальные имена в PATH проверяются отдельно при установке. Архивные профили служат для анализа, повторная сборка получает свои профили. Для второй сборки в выбранном каталоге остаются `compiler/`, `training/`, `unpacked/`, `driver/` и `igcc-0.2.2/dist/` с новым deb.

## Проверки и замеры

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
python3 bench/suite.py build/results/projects.json --projects zlib fmtlib ninja-build --rounds 5
python3 bench/iteration.py build/results/iteration.json --rounds 5
python3 bench/suite.py build/results/projects-release.json --projects zlib fmtlib ninja-build --config Release --rounds 5
python3 bench/suite.py build/results/projects-debug.json --projects zlib fmtlib ninja-build --config Debug --rounds 5
```

Каталог исходников для измерений задаёт `UPSTREAM`, по умолчанию `/var/tmp/igcc/upstream`. В нём ожидается по одной версии zlib, fmtlib, ninja-build и qcustomplot. Для тренировки берутся другие исходники. Для расширенного теста запуска с `--startup-only` нужен также `clang-19`. Не запускай параллельно с сериями сборку компилятора. Время основной команды измеряет Python через монотонные часы, в JSON записываются все повторы.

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

## Графики и замер своего проекта

Универсальный тест своего проекта описан в [README](../README.md). В нём CMake конфигурируется заново для каждого прогона. Файловый кеш ядра Linux не очищается. Можно использовать `--rounds 1` для проверки команд, для содержательных выводов нужно несколько повторов.

```bash
python3 bench/cmake_project.py ~/my-project build/comparison.json \
    --config RelWithDebInfo -j4 --rounds 5 --test
python3 bench/report.py build/comparison.html build/comparison.json
python3 bench/report.py dist/igcc_0.2.2_report.html
python3 tests/results.py
```

Без списка JSON скрипт берёт девять серий установленного выпуска из `docs/results/<VERSION>/`. Он проверяет версию, сопоставляет идентификаторы сборки, заново вычисляет медианы по сырым значениям и проверяет их соответствие таблицам. В конце отчёта приведены отдельные эксперименты по выбору варианта GCC, линковщика и языка драйвера. Их исходные файлы находятся в `docs/results/`. В этих экспериментах драйвер igcc не участвовал.

Файл HTML работает локально без сервера, внешних ресурсов и JavaScript. Ссылки ведут к отдельным разделам, флажок над первой диаграммой открывает все времена в миллисекундах. Сгенерировать отчёт по готовым данным можно и на macOS. Чтобы увидеть собственные замеры, передай имена их файлов после имени HTML. Например, `python3 bench/report.py build/projects.html build/results/projects*.json`.

Команда `python3 tests/results.py` сверяет опубликованные данные текущего выпуска. Она проверяет расписание замеров и счётчики кеша, совпадение двух выборок с повторной сборкой, численные итоги DejaGNU в документации и формирование отчёта. Для этой проверки достаточно Python 3 со стандартной библиотекой. Чтобы заново запустить сам GCC, используй команды из раздела «Проверки и замеры».

## Установка deb в чистую Debian

Для проверки зависимостей deb использовалась отдельная минимальная система, созданная `mmdebstrap` на Debian 13 arm64. Нужны доступ к репозиторию Debian и место под две копии системы. Тест предназначен для доверенного пакета и базового каталога. Команда `tests/minbase` использует chroot и монтирует proc во временном пространстве имён. Все установки и удаление тестируемого пакета выполняются в копии системы.

```bash
sudo apt install mmdebstrap
lab=$(sudo mktemp -d /var/tmp/igcc-minimal.XXXXXXXX)
sudo mmdebstrap --variant=minbase --mode=root --format=directory --architectures=arm64 \
  --skip=cleanup/apt/lists --aptopt='Acquire::Retries "3"' --aptopt='Acquire::Languages "none"' \
  trixie "$lab/root" http://deb.debian.org/debian
sudo tests/minbase "$lab/root" "$lab/trial" dist/igcc_0.2.2_arm64.deb
```

Каталог `trial` должен быть новым. Сначала проверяется установка только deb и его обязательных зависимостей, затем доустанавливаются CMake и Ninja. При повторении теста укажи новый каталог вместо trial. Для отладки после завершения оба дерева остаются на диске.

## Пакетный запуск тестов GCC

Для двенадцати групп выше есть [общая команда](../tests/selected.py). Если под Linux всего четыре виртуальных ядра, можно выполнять до трёх независимых наборов одновременно. На машине с небольшим объёмом памяти уменьши значение `-j`. Для сравнения модулей с G++ используй те же исходники, системные заголовки и окружение.

```bash
python3 tests/selected.py "$WORK/src" build/results/selected -j3
python3 tests/selected.py "$WORK/src" build/results/system --baseline --group modules
python3 tests/compare_sums.py build/results/system/modules/g++.sum build/results/selected/modules/g++.sum
```

Каждый запуск сохраняет полные журналы в подкаталогах и краткие сводки рядом с ними. Код возврата ненулевой, если хотя бы одна группа завершилась с ошибкой. На этой VM такое поведение ожидается у обеих команд для `modules`. Для отдельной проверки поиска программ драйвером доступна команда `python3 tests/integration.py --installed Contracts.test_driver_prefix_with_shadowed_path`.
