# Сборка igcc на Debian 13 amd64

Для первого запуска на Intel Core i3 M 380 с 5,6 ГиБ ОЗУ разумно начать с **Clang 19, PGO и ThinLTO без BOLT**. PGO использует профиль реальных вызовов компилятора. ThinLTO позволяет оптимизировать код из нескольких объектных файлов при линковке. Обе технологии применяются к самому GCC. В проектах пользователя по-прежнему работают драйверы `gcc-14` и `g++-14` из Debian и пересобранные `cc1` и `cc1plus`.

Для короткой проверки совместимости есть [однопроходная сборка](#однопроходная-сборка). Полная [инструкция для arm64](BUILD.md) остаётся в силе.

## Перед запуском

Выполняй команды из корня репозитория под обычным пользователем. Для всех деревьев ниже выбери локальный диск Linux и абсолютные пути без пробелов. Укажи отдельный каталог под домашней директорией. Без явного `WORK` действуют прежние значения в `/var/tmp/igcc`.

```bash
set -euo pipefail
export LC_ALL=C
unset CC CXX GCC_EXEC_PREFIX COMPILER_PATH LIBRARY_PATH CFLAGS CXXFLAGS CPPFLAGS LDFLAGS
export RUN_DIR="$HOME/igcc-amd64"
export TRAIN_SRC="$RUN_DIR/train-src"
export TMPDIR="$RUN_DIR/tmp"
mkdir -p "$RUN_DIR" "$TMPDIR"
dpkg --print-architecture
gcc -dumpmachine
gcc -dumpfullversion
gcc -v
gcc -print-multi-lib
dpkg-query -W gcc-14 g++-14
if [ -f debian-source/debian/changelog ]; then
    dpkg-parsechangelog -ldebian-source/debian/changelog -SVersion
else
    dpkg-query -W gcc-14-source
fi
free -h
if command -v swapon >/dev/null; then swapon --show; fi
df -h "$RUN_DIR"
```

На стенде в изолированной Debian 13.8 проверены `amd64`, `x86_64-linux-gnu` и GCC 14.2.0. Исходники и оба драйвера имеют версию Debian `14.2.0-19`. Скрипты сверяют их перед сборкой. При работе из архива с вложенным `debian-source/` используется его версия.

* Для сборки из Git нужны `build-essential gcc-14 g++-14 gcc-14-source libgmp-dev libmpfr-dev libmpc-dev libisl-dev libzstd-dev zlib1g-dev flex bison texinfo autoconf2.69 quilt patchutils`. Инструменты распаковки и применения патчей Debian также должны быть установлены. Для сборки из архива проверь `sharutils gawk lsb-release m4 libtool`.
* Для Clang нужны `clang-19 llvm-19 lld-19 libclang-rt-19-dev`. Для приведённых ниже замеров нужен пакет `time`. На amd64 при отсутствии `ld.mold` скрипт выбирает GNU ld.bfd на тех этапах, где обычно используется mold. Стадии с LLVM и ThinLTO используют LLD 19.
* Для обучения используются исходники libpng и jsoncpp. Если их нет в `TRAIN_SRC` и в поставленном `corpus/`, скрипт вызовет `apt-get source libjsoncpp-dev libpng-dev`. В таком случае нужны настроенные источники `deb-src`. Архив с корпусом не требует их для обучения.
* Пакет `bolt-19` нужен только для отдельного запуска BOLT. Общий скрипт `tools/install-build-deps` устанавливает расширенный набор, включая BOLT. Не запускай его, если всё необходимое уже есть.

## Основная сборка

```bash
export IGCC_HOST=clang JOBS=2 THINLTO_JOBS=1
export WORK="$RUN_DIR/clang-pgo"
tools/build-gcc prepare
/usr/bin/time -v -o "$WORK/instrument.time" tools/build-gcc instrument
/usr/bin/time -v -o "$WORK/train.time" tools/build-gcc train
/usr/bin/time -v -o "$WORK/optimize.time" tools/build-gcc optimize
test -f "$WORK/optimize.ok"
```

Первый проход собирает инструментированные программы. Используй их только для обучения. На втором шаге реальные драйверы Debian вызывают эти программы через приватный `COMPILER_PATH`. Обучение идёт последовательно на C, C++, маленьких входах и препроцессоре. Для Clang должны получиться два файла `profiles/gcc-*.profraw`, которые объединяются в `compiler.profdata`.

На последнем шаге первый проход перемещается в `instrumented/`, а готовые программы появляются в `build/gcc/`. Остальной GCC, включая системный `lto1`, остаётся установленным из Debian. Скрипт не запускает `make install`.

| Настройка | amd64 | arm64 |
| --- | --- | --- |
| `JOBS` без явного значения | 2 задания Make | 4 задания Make |
| `THINLTO_JOBS` при сборке GCC с помощью Clang | По умолчанию один поток обработки модулей ThinLTO. Параметр `--threads` LLD равен `JOBS` | Прежнее `--thinlto-jobs=$JOBS` |
| Одновременные тяжёлые линковки на стадии optimize | `--enable-link-serialization=1` | То же |
| Потоки отдельного BOLT | `JOBS`, по умолчанию 2 | Прежнее значение 4 |

Это начальная настройка для старого ноутбука. Фактическая загрузка зависит от содержимого исходников, числа параллельных процессов и свободной памяти. Логи лежат в `$WORK` — `unpack.log`, `configure.log`, `configure-plugin.log`, `instrument.log`, `train.log`, `optimize.log`. Для повторной попытки **после сбоя на optimize** с прежними компиляторами и профилем можно уменьшить параллелизм.

```bash
JOBS=1 THINLTO_JOBS=1 tools/build-gcc optimize
```

Для смены архитектуры, версии, исходных патчей, компилятора сборки или стратегии оптимизации используй свежий `WORK`. Для варианта с GNU GCC в роли компилятора сборки задай `IGCC_HOST=gcc` и отдельный каталог до `prepare`, затем повтори те же шаги. GNU GCC использует собственные `.gcda` и `-flto=jobserver`. Параметр `THINLTO_JOBS` на него не влияет.

## Однопроходная сборка

Так можно быстро проверить выбор архитектуры, конфигурацию, применение патчей и запуск новых программ без подготовки учебного корпуса. Вариант с GNU GCC работает без LLVM.

```bash
export WORK="$RUN_DIR/plain-gcc" IGCC_HOST=gcc JOBS=2
tools/build-gcc plain
test -f "$WORK/plain.ok"
```

Пути к программам те же. Для этого варианта журнал сборки называется `plain.log`. В нём отсутствуют стадии PGO, LTO и BOLT. Для проверки такой сборки есть `tools/package --plain`. Она создаёт `igcc_0.4.0~plain_amd64.deb`, который Debian считает более ранней версией по сравнению с `0.4.0`. Для последующего обучения выбери отдельный каталог. `make source` рассчитан на обученную сборку.

## Проверка до установки

Временный каталог ниже содержит только ссылки на `cc1` и `cc1plus`. Остальные программы выбирает штатный драйвер. Сначала сравни встроенные макросы и тип объектного файла. Проверка специально обходится без системных заголовков и линковки, чтобы различить поддержку ABI компилятором и наличие библиотек этого ABI.

```bash
probe=$(mktemp -d "$RUN_DIR/probe.XXXXXXXX")
ln -s "$WORK/build/gcc/cc1" "$probe/cc1"
ln -s "$WORK/build/gcc/cc1plus" "$probe/cc1plus"
test "$(COMPILER_PATH="$probe" gcc-14 -print-prog-name=cc1)" = "$probe/cc1"
test "$(COMPILER_PATH="$probe" g++-14 -print-prog-name=cc1plus)" = "$probe/cc1plus"
printf '%s\n' 'int square(int x) { return x*x; }' >"$probe/square.c"
for abi in -m64 -m32 -mx32; do
    for compiler in gcc-14 g++-14; do
        name="$probe/$compiler$abi"
        "$compiler" "$abi" -dM -E "$probe/square.c" >"$name.stock"
        COMPILER_PATH="$probe" "$compiler" "$abi" -dM -E "$probe/square.c" >"$name.candidate"
        cmp "$name.stock" "$name.candidate"
        COMPILER_PATH="$probe" "$compiler" "$abi" -O2 -c "$probe/square.c" -o "$name.o"
        readelf -h "$name.o" | grep -E 'Class:|Machine:'
    done
done
```

Для `-m64` ожидается ELF64 x86-64, для `-m32` — ELF32 i386, для `-mx32` — ELF32 x86-64. Для запуска и линковки программ под другими ABI потребуются соответствующие системные библиотеки и поддержка ядра. Равенство макросов ещё не доказывает работоспособность Qt, модулей, исключений, отложенного разбора шаблонов и диагностики. Дальше нужны обычные интеграционные тесты проекта.

Команда `tools/package` создаёт deb из PGO-сборки. Для `plain.ok` предусмотрена явная команда `tools/package --plain`. Эти команды записывают файлы в `build/` и `dist/` репозитория. Для учебного варианта `--plain` к версии добавляется `~plain`. У двух профильных вариантов одной версии с BOLT и без него имя совпадает. Сохрани каждый результат перед упаковкой следующего варианта.

Можно проверить содержимое своего deb и запустить интеграционные тесты из временного каталога. Версия берётся из `VERSION`, если её не переопределили при упаковке. Отдельный драйвер нужен, чтобы тесты использовали именно распакованные программы.

```bash
deb="dist/igcc_${VERSION:-$(cat VERSION)}_amd64.deb"
tools/check-package "$deb"
trial=$(mktemp -d "$RUN_DIR/test.XXXXXXXX")
dpkg-deb -x "$deb" "$trial/unpacked"
ln -s /usr/libexec/gcc "$trial/unpacked/usr/libexec/gcc"
front="$trial/unpacked/usr/libexec/igcc/14"
test -x "$front/g++-mapper-server"
key=$(awk '/^cache key / {print $3}' "$trial/unpacked/usr/share/doc/igcc/build-info")
test "${#key}" = 32
make BUILD="$trial/bin" FRONTENDS="$front" CACHE_KEY="$key" all
IGCC_BINDIR="$trial/bin" IGCC_TEST_FRONTENDS="$front" python3 tests/integration.py
```

При таком запуске недоступны проверки, которым требуется системная установка. Остальной охват зависит от наличия Qt, ccache, mold и инструментов из [инструкции сборки](BUILD.md).

## Пакет и архив исходников

После основного варианта с PGO и ThinLTO выполни команды из корня проекта. Для сравнения двух упаковок из идентичных исходников и профилей используется время из журнала пакета. Подготовленный архив включает исходники и обучение для x86-64. У архивов ARM до сих пор используется имя без суффикса архитектуры.

```bash
export SOURCE_DATE_EPOCH=$(dpkg-parsechangelog -lpackaging/changelog -S Timestamp)
make release
make source
(cd dist && sha256sum -c igcc_0.4.0_amd64.deb.sha256 igcc_0.4.0_amd64_source.tar.gz.sha256)
tools/check-source dist/igcc_0.4.0_amd64_source.tar.gz "$RUN_DIR/check-source"
```

## Сборка с BOLT для пилота

На Ryzen с 31 ГиБ в [пробной сборке](../review/bolt/README.md) пиковый RSS этапа BOLT составил около 8,6 ГиБ. Для пилота amd64 использованы пять потоков BOLT. На старом ноутбуке готовый пакет запускается без этой нагрузки. Чтобы повторить путь выпуска, после стадии `optimize` выбери команды ниже **вместо** упаковки через `make release`. Для каждой сборки с разным содержимым выдели свой каталог вывода, чтобы не затереть проверенную пару deb и архива.

```bash
export SOURCE_DATE_EPOCH=$(dpkg-parsechangelog -lpackaging/changelog -S Timestamp)
JOBS=5 tools/bolt-experiment
make release-bolt
make source
(cd dist && sha256sum -c igcc_0.4.0_amd64.deb.sha256 igcc_0.4.0_amd64_source.tar.gz.sha256)
tools/check-source dist/igcc_0.4.0_amd64_source.tar.gz "$RUN_DIR/check-source-bolt"
```

### Отдельный опыт с BOLT

Для экономии памяти остановись после `tools/build-gcc optimize`. Если ресурсов достаточно, можно проверить дополнительную оптимизацию двух программ после линковки. Верни `WORK` к каталогу полной сборки с PGO, если до этого проверял `plain`.

```bash
export WORK="$RUN_DIR/clang-pgo" IGCC_HOST=clang
JOBS=1 /usr/bin/time -v -o "$WORK/bolt.time" tools/bolt-experiment
tools/package --bolt
```

BOLT берёт двоичные файлы с релокациями из `build/gcc/`, обучает инструментированные копии и складывает результат отдельно в `bolt/final/`. В [замере BOLT для arm64 0.3.0](../releases/0.3.0/build/r030-bolt.time) максимальный RSS отдельного процесса достигал 6 899 536 КиБ. [Для optimize](../releases/0.3.0/build/r030-optimize.time) он составлял 1 776 776 КиБ. Эти данные относятся к другой архитектуре. На ноутбуке измеряй память заново. Один поток не гарантирует, что программа поместится в ОЗУ.

## Повтор с готовыми профилями

Для доверенного архива исходников с профилем Clang, проверенным по внешней контрольной сумме, можно пропустить инструментирование и обучение. Выполни в корне **распакованного архива** с новым каталогом `WORK`.

```bash
WORK="$RUN_DIR/replay" JOBS=2 THINLTO_JOBS=1 tools/replay-profile --no-bolt
```

Без параметра `--no-bolt` используется BOLT, если в архиве есть `bolt-data.tar.gz`. Для архива с одним профилем PGO нужны обычные зависимости сборки с Clang, включая `llvm-profdata-19`. Скрипт требует версию архива и проверяет контрольные суммы всех переданных профилей, включая BOLT при пропуске его запуска. При наличии `reference.sha256` он сравнивает контрольные суммы построенных программ с эталоном. Различия служат поводом проверить пути, версии инструментов и конфигурацию.

* Внутри рабочего каталога `host` хранит имя компилятора сборки, а `target` — целевую платформу GCC. Профиль от arm64 нельзя подать в сборку amd64 и наоборот.
* В архивах с версии 0.3.1 обязателен `target`. Для архивов до 0.3.1 и старых рабочих деревьев без этой метки разрешён только прежний вариант arm64. Сам исходный код можно заново собрать и обучить на другой поддерживаемой машине в новом рабочем каталоге.
* Файлы `.gcda` GNU GCC привязаны к путям объектов. Команда `replay-profile` предназначена для профилей Clang.

## Откуда взялись флаги

В обоих вариантах остаются `--enable-languages=c,c++ --disable-bootstrap`, `--enable-default-pie`, `--enable-multiarch`, версия из Debian и нативные `--build`, `--host`, `--target`. Собирается цель `all-gcc`. Из полного дистрибутива GCC не пересобираются остальные языки и библиотеки целевой платформы.

| Что настраиваем | amd64 | arm64 |
| --- | --- | --- |
| Целевая платформа | `x86_64-linux-gnu` | `aarch64-linux-gnu` |
| Параметры GCC для архитектуры | `--enable-cet --with-arch-32=i686 --with-abi=m64 --with-multilib-list=m32,m64,mx32 --enable-multilib --with-tune=generic` | `--enable-fix-cortex-a53-843419 --with-arch-directory=arm64` |
| Флаги сборки программ GCC с помощью Clang | `-march=x86-64 -mtune=generic` | `-mtune=apple-m1` |

Флаги сборки x86-64 не требуют AVX и не повышают минимальный уровень до x86-64-v2 или x86-64-v3. Они не добавляются к пользовательским командам. На стенде параметры CET, ABI и multilib сверены с выводом `gcc -v` и `gcc -print-multi-lib`. Наличие всех трёх ABI в штатном GCC ещё нужно подтвердить для каждой новой пары `cc1` и `cc1plus` проверкой выше.

* `debian/rules2`, строки 661–707, и `debian/rules.defs`, строки 1872–1879, задают CET, ABI и варианты multilib. В верхнем `src/configure` проверка линковки программы с `-m32` в строках 10425–10448 выполняется, когда настройка multilib не указана. Явное `--enable-multilib` сохраняет поддержку всех трёх ABI при сборке одних инструментов. Пути библиотек определены в `src/gcc/config/i386/t-linux64`.
* Для Debian в `debian/rules.defs`, строки 1328–1334, не включается `with_ssp_default`. В `src/gcc/configure.ac`, строки 7022–7038, значение по умолчанию для `--enable-default-ssp` выключено. Этот параметр дополнительно не задаётся.
* `debian/rules.patch`, строки 313–367, генерирует `src/gcc/distro-defaults.h`. Принудительный `DIST_DEFAULT_CF_PROTECTION` относится к ветке Ubuntu. Параметр `--enable-cet` в Debian и проверка `-fcf-protection` при сборке вспомогательных библиотек в `src/config/cet.m4` сохраняются. Пользовательский `-fcf-protection` остаётся под управлением штатного драйвера.
* У пакета из Debian явно указано `--disable-vtable-verify`. В `src/gcc/configure.ac`, строки 1003–1010, это поведение по умолчанию. Параметры сборки библиотек Fortran и Objective-C здесь не требуются.
* Штатная сборка включает дополнительные цели NVPTX и AMD GCN. При подготовке исходников igcc применяются `nonvptx nogcn`, а [драйвер](../src/igcc.c) передаёт команды с `-fopenmp*`, `-fopenacc*` и `-foffload*` системному GCC вместе с его штатными программами. Для таких команд эффект пересборки компилятора не ожидается.

## Что остаётся на машине

Компиляторы, профили, временные файлы и журналы из примеров находятся в `RUN_DIR`, готовые пакеты и промежуточные каталоги упаковки — в `dist/` и `build/` репозитория. Команды не заменяют системный GCC. Для отмены эксперимента перестань использовать приватный каталог компиляторов, сохрани нужные журналы и убери только созданные каталоги. Установка зависимостей или deb — отдельные системные действия, их учитывай в журнале стенда.
