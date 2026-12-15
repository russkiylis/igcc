# Как воспроизвести сборку на Debian

## Исходные условия

Гостевая Debian 13 trixie arm64, GCC и G++ 14.2.0-19, тот же выпуск `gcc-14-source`. Для тренировки и замеров нужны исходные пакеты, поэтому в APT должны быть включены соответствующие записи deb-src. На машине разработки доступны 4 vCPU и 7,7 ГиБ RAM. Для тяжёлых этапов использовался локальный диск Linux. Сборку в общих папках хоста лучше не запускать.

Выполняй команды из корня проекта. Для установки пакетов нужны права администратора. Исходники и результаты сборки можно хранить в любом доступном каталоге с абсолютным путём без пробелов. В примерах ниже путь совпадает с использованным для измерений. Для нового запуска нужен свободный рабочий каталог.

```bash
sudo tools/install-build-deps
export WORK=/var/tmp/igcc/pgo
export JOBS=4
make compiler
make bolt
make release
(cd dist && sha256sum -c igcc_0.1.2_arm64.deb.sha256)
sudo apt install ./dist/igcc_0.1.2_arm64.deb
make test
```

`make compiler` последовательно выполняет три вызова `tools/build-gcc` с аргументами `instrument`, `train` и `optimize`. В начале сборки применяются патчи Debian, затем [изменение порога сборщика мусора GCC](../patches/ggc-headroom.patch). Результат первого прохода устанавливать нельзя. Он пишет служебные счётчики на диск.

`make bolt` отдельно профилирует программы компиляции после PGO и LTO, применяет BOLT к обеим. Для выпуска `make release` упаковывает именно эти файлы и проверяет содержимое через `tools/check-package`. Цель `make deb` позволяет собрать базовый вариант без BOLT. Не переименовывай эти два варианта в одну и ту же версию при сравнении. Например, для базового варианта можно выполнить `make deb VERSION=0.1.2~pgo`.

## Что хранится в WORK

| Путь | Содержимое |
|---|---|
| `src/` | GCC с патчами Debian и заголовком distro-defaults.h |
| `instrumented/` | Дерево первого прохода после перехода к optimize |
| `profiles/` | Данные gcda от первого прохода и учебных задач |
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

`tools/source-bundle` создаёт отдельный архив с кодом проекта, исходниками GCC из Debian, материалами тренировки, скриптами и профилями. В распакованном архиве каталог `debian-source/` соответствует содержимому `/usr/src/gcc-14`. В каталоге `corpus/` находятся исходные пакеты обучения. Чтобы обойтись без их повторной загрузки, перед стадией train распакуй каждый файл dsc командой `dpkg-source -x` в каталоге для TRAIN_SRC и задай эту переменную абсолютным путём. Повторная тренировка может давать другие счётчики. Побайтовая воспроизводимость самого пакета не предполагается.

## Проверки и замеры

```bash
sudo apt install re2c qtbase5-dev binutils-gold lld libeigen3-dev libgtest-dev dejagnu strace
bench/fetch
mkdir -p build/results
tests/trace
tests/upstream build/results/upstream
tests/dejagnu "$WORK/src" build/results/compat-gcc gcc compat.exp
tests/dejagnu "$WORK/src" build/results/compat-g++ g++ compat.exp
tests/dejagnu "$WORK/src" build/results/extra-gcc gcc pch.exp lto.exp
tests/dejagnu "$WORK/src" build/results/extra-g++ g++ pch.exp lto.exp
tests/dejagnu "$WORK/src" build/results/torture-gcc gcc execute.exp
python3 tests/differential.py build/results/diff-800.json --suite "$WORK/src/gcc/testsuite"
python3 tests/differential.py build/results/diff-3000.json --suite "$WORK/src/gcc/testsuite" --count 1500
python3 bench/phases.py build/results/debian-phases.json
python3 bench/components.py build/results/components.json --rounds 9
python3 bench/suite.py build/results/installed.json --frontends --rounds 9
python3 bench/ggc.py build/results/eigen.json --installed --rounds 7
python3 bench/cli.py build/results/cli.json
python3 bench/oneshot.py build/results/oneshot.json --rounds 7
python3 bench/suite.py build/results/projects.json --projects zlib fmtlib ninja-build --rounds 5
python3 bench/iteration.py build/results/iteration.json --rounds 5
```

Каталог исходников для измерений задаёт `UPSTREAM`, по умолчанию `/var/tmp/igcc/upstream`. В нём ожидается по одной версии zlib, fmtlib и ninja-build. Для тренировки берутся другие исходники. Не запускай параллельно с сериями сборку компилятора. Время основной команды измеряет Python через монотонные часы, в JSON записываются все повторы.

`make test-driver` проверяет локально собранный драйвер. Если приватные программы компиляции ещё не установлены, GCC найдёт штатные. Поэтому выпуск проверяется отдельно через `make test`, где проверяется путь к новым исполняемым файлам и отличие от системных бинарников.

`tests/differential.py` берёт фиксированную выборку из gcc.c-torture и g++.dg, сравнивает коды возврата, stdout, stderr и SHA-256 объектных файлов при фиксированных параметрах. Программы из выборки не запускаются. Директивы DejaGNU не интерпретируются. Это проверка эквивалентности поведения двух компиляторов на выбранных входах. Количество одинаковых отказов выделяется отдельно.

`tests/dejagnu` запускает [наборы GCC через DejaGNU](https://gcc.gnu.org/install/test.html) из установленного пакета исходников. Для [проверки совместимости](https://gcc.gnu.org/onlinedocs/gccint/compat-Testing.html) исполняемые программы собираются из отдельных файлов штатным и изменённым GCC в разных сочетаниях. Файлы для запуска `runtest` формируются по образцу `contrib/test_installed` из GCC 14.2. Каждому запуску нужен отдельный новый каталог логов. Чтобы проверить исходное поведение двух одинаковых системных компиляторов, добавь к вызову переменную окружения `BASELINE=1`. Для выполнения тестов с запуском полученных программ используй обычную учётную запись.

## Дополнительные эксперименты

```bash
sudo apt install libjemalloc2 libmimalloc3 libtcmalloc-minimal4t64
python3 bench/suite.py build/results/candidates.json --frontends --rounds 7 \
  --candidate "PGO=$WORK/build/gcc" --candidate "BOLT=$WORK/bolt/final"
python3 bench/tuning.py build/results/tuning.json --pipe --ninja --allocators
```

BOLT требует неочищенные бинарники, таблицу символов и релокации. Его результаты находятся отдельно от базового прохода. Для выбора другого проверенного каталога с двумя программами при упаковке предусмотрен параметр окружения `IGCC_BINARIES`. Изменение отпечатка бинарников меняет пространство имён кеша. Пробные подстановки аллокаторов применяются только внутри тестового процесса.
