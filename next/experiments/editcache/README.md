# igcc-edits · C and C++ drivers for header changes

[По-русски](#по-русски) · [The driver](../../../src/igcc.c) · [Tests](smoke.py) · [How ccache works](https://ccache.dev/manual/4.11.2.html#_the_depend_mode)

**Keep more cached objects after editing a shared header.** Point CMake at two compiler paths. The add-on uses the GCC 16.2 toolchain from `igcc 0.5.0~exp2` on Debian 13 amd64 and an ordinary local ccache. No PCH, project-specific tracer, daemon or launcher is required. It leaves the system compilers and the existing igcc drivers in place.

### What changes

On eligible `-c -MD` commands the regular igcc driver enables ccache dependency mode. It avoids a separate preprocessing step on a miss. One modified header can invalidate every object that uses it, even when a particular translation unit ignores the edited setting.

This add-on defaults to `adaptive`. When an existing regular object specified with `-o FILE` is older than the single C or C++ source, it chooses dependency mode. On other eligible commands the driver allows ccache to try its preprocessor lookup after a direct miss. A matching result can recover an object. A miss runs GCC on the original file with `run_second_cpp=true` to retain diagnostic contexts. The file dates only select the search strategy. They cannot approve a cache hit.

A true miss can cost extra preprocessing. Expect a slower cold build with an empty cache and possible regressions on edits that affect most files. Compiling a new body in dependency mode may leave no preprocessor entry for that body on the next header edit. Choose `preprocess` if that trade-off is undesirable. The two modes share a cache namespace for this revision. Switching from an older package starts a fresh namespace.

Both lookup strategies are standard ccache features. This package selects between them in igcc. It does not include the research cache, a different frontend, altered C++ semantics or relaxed cache checks. Use a trusted local build directory. The usual [ccache limitations](https://ccache.dev/manual/4.11.2.html#_the_direct_mode) still apply, including newly appearing headers. Clear the build and try a fresh cache when changing the toolchain or include search setup.

### Try it in one project

Install the matching igcc exp2 and ccache first. In a directory containing the add-on package and its adjacent checksum file, run the following. Use a **new** build directory for CMake. Keep any existing build and its compiler selection.

~~~sh
sha256sum -c igcc-edits_0.5.1.edits2_amd64.deb.sha256
sudo apt install ./igcc-edits_0.5.1.edits2_amd64.deb
~~~

You can instead run `dpkg-deb -x igcc-edits_0.5.1.edits2_amd64.deb "$HOME/igcc-trial"` as your normal user and prepend `$HOME/igcc-trial` to the `bin` path below. The dependencies are the same. In your project directory, run

~~~sh
bin=/usr/lib/igcc-edits/bin
mkdir -p out/edits
export CCACHE_DIR="$PWD/out/edits/cache"
cmake -S . -B out/edits -G Ninja \
  -DCMAKE_C_COMPILER="$bin/igcc" -DCMAKE_CXX_COMPILER="$bin/ig++" \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON -DCMAKE_UNITY_BUILD=OFF
time cmake --build out/edits -j4
ccache -s
# Edit and save a shared header, then measure the real rebuild.
time cmake --build out/edits -j4
ccache -s
~~~

Use the same `CCACHE_DIR` for later builds. Do not set another ccache launcher on top of this driver. In an IDE select the two compiler paths in a new kit or toolchain and set the cache directory in the build environment. CMake should identify GNU 16.2.0. The package only touches `/usr/lib/igcc-edits` and its documentation. Switch back to the previous build directory, then remove the package with `sudo apt remove igcc-edits` if desired. A private cache belongs to the project and remains until you remove that dedicated directory.

| Build environment | Effect |
|---|---|
| Unset `IGCC_CACHE` or `IGCC_CACHE=adaptive` with this add-on | Use dependency mode for a newer source, allow preprocessor fallback otherwise |
| `IGCC_CACHE=preprocess` | Always allow preprocessor fallback for eligible full `-MD` builds |
| `IGCC_CACHE=auto` | Use the existing igcc dependency policy |
| `IGCC_CACHE=1` | Also cache other eligible commands, keeping dependency mode for full `-MD` |
| `IGCC_CACHE=0` | Disable the igcc cache launcher |
| `IGCC_TRACE=1` | Print the chosen driver, cache, pipe and linker policies |

The unmodified downloadable exp2 launcher predates `preprocess` and `adaptive`. Select the edits driver or rebuild from the updated source. The shortcut is bypassed for `-MMD`, PCH generation, modules, explicit tracing and other unsupported commands. The GCC 13–15 compatibility drivers keep their existing pass-through behavior.

### Build from the included source

The binary package contains `/usr/share/doc/igcc-edits/source.tar.xz`. Extract the archive into an empty directory, enter `igcc-edits-0.5.1-edits2` and run the following as a normal user on Debian 13 amd64 with igcc exp2, ccache, gcc-14, libc6-dev, CMake, Ninja, binutils, dpkg-dev, diffutils, xz-utils and Python 3.11 or newer. The build creates a new directory, checks the unpacked binaries, then writes both artifacts with checksums.

~~~sh
sha256sum -c SHA256SUMS
python3 -B -Werror -m unittest discover -s next/experiments/editcache
bash next/experiments/editcache/package "$PWD/result"
~~~

## По-русски

**Для пересборки после правки общего заголовка.** Этот небольшой пакет добавляет два отдельных пути к уже установленному GCC 16.2 из igcc exp2. В обычном режиме igcc старается сократить затраты на первую сборку. Здесь, если прямой поиск в ccache не нашёл объект, разрешаем сравнить текст после препроцессора. Когда правка заголовка не меняет этот текст, ccache может вернуть готовый объект. При настоящем промахе дополнительная обработка занимает время. Чистая сборка и изменение одного исходника могут стать медленнее.

Понадобятся Debian 13 amd64, `igcc 0.5.0~exp2` и `ccache`. Установка и пример запуска приведены выше. Создай новый каталог сборки и укажи `/usr/lib/igcc-edits/bin/igcc` для C, `/usr/lib/igcc-edits/bin/ig++` для C++. В настройках IDE это отдельный комплект компиляторов. Переменную `CCACHE_DIR` задай в окружении сборки. Используй один и тот же каталог на первом и последующих запусках. Дополнительный запуск ccache через CMake не нужен.

По умолчанию здесь работает `adaptive`. Если один исходник новее существующего объектного файла из `-o ФАЙЛ`, выбирается режим зависимостей. В остальных подходящих командах после прямого промаха ccache проверяет ещё и текст после препроцессора. Даты только выбирают режим. Решение о возврате объекта принимает ccache. При настоящем промахе компилятор читает оригинальный файл, чтобы сохранить контекст ошибок в макросах.

После сборки нового тела функции в режиме зависимостей для него может отсутствовать запись по результату препроцессора. При следующей правке общего заголовка этот файл иногда придётся скомпилировать ещё раз. Для постоянной проверки через препроцессор выбери `IGCC_CACHE=preprocess`. Обе стратегии используют общий кеш в пределах этой версии. После обновления старый кеш нужно прогреть заново. Переменная `IGCC_CACHE=auto` возвращает старое поведение, `IGCC_CACHE=0` отключает кеш со стороны igcc, `IGCC_TRACE=1` показывает принятое решение. Обычная версия exp2 ещё не знает двух новых значений. Для отката вернись к прежнему каталогу сборки и удали дополнение командой `sudo apt remove igcc-edits`. Системный GCC и исходный igcc останутся на месте. Каталог кеша хранится отдельно.

Первую сборку и время после правки измеряй отдельно. Для сравнения проверь одни и те же изменения на одинаковом числе задач. Повторный запуск без сохранённой правки покажет скорость проверки Ninja. Если появились новые заголовки на путях поиска или поменялся компилятор, перепроверь результат в чистом каталоге с новым кешем.
