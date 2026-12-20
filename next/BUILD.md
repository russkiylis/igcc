# Build the GCC 16.2 development package

**C and C++ on Debian 13, amd64 and arm64.** The default engine is GNU GCC 16.2.0. The system compiler and runtime libraries stay in place. GCC 14 and Clang 19 are build tools. The version of the compiler being built comes from the GNU archive, pinned by SHA-256.

## Build from a checkout

Start with a fresh directory on a Linux filesystem, without spaces. Install the build dependencies once. Build as a regular user.

```sh
sudo apt install build-essential gcc-14 g++-14 curl ca-certificates xz-utils \
  libgmp-dev libmpfr-dev libmpc-dev libisl-dev libzstd-dev zlib1g-dev \
  flex bison texinfo gawk patch clang-19 llvm-19 libclang-rt-19-dev \
  lld-19 bolt-19 python3
make test-driver
make JOBS=4 THINLTO_JOBS=2 release
```

- `make` builds only the small launcher in `build/native`. It needs the installed toolchain to compile code.
- `make prepare` downloads the GNU source and two small, separate training inputs. [The download script](tools/materials) verifies all three checksums. For offline use set `IGCC_DISTFILES` to the directory with those three tarballs.
- `make compiler` builds the original GNU compiler with the matching headers, plugins and runtimes. Then it builds the optimized C, C++ and LTO programs and installs their matching GCC plugin headers. See [the porting notes](PORTING.md).
- `make deb` adds the Debian package. `make release` also prepares corresponding source, training data, license texts and build instructions. Use `make source` to add source after an existing package build.
- `IGCC_WORK` selects the build directory. Use a fresh one after changing source, patches, configuration or profile inputs. The default is `build/gcc16`. The packaged files are also copied to `dist`.
- For the original compiler sources with only host-side optimization, use `IGCC_VARIANT=tuned`. The `native` variant adds the reviewed source patches. `IGCC_FLAVOR=thin` omits BOLT. Keep experimental builds in separate directories. The optional location-table experiment is outside the package.
- For the older GCC 14 workflow set `IGCC_BASE=14` and follow the historical build instructions. It uses `packaging/VERSION`.

## Rebuild the corresponding source

Extract the matching source archive, enter its top directory and run `sha256sum -c SHA256SUMS`, then `bash rebuild` on the same Debian architecture. The package is written to `build/gcc16/dist`. The archive includes the captured compiler profiles for inspection. The normal rebuild regenerates them. Build paths, training order and tool versions can change the binary hashes.

## Try the package

Choose the file for your architecture. Keep a copy of any earlier igcc package you may want to restore. Installing the development package upgrades the `igcc` package.

```sh
sudo apt install "./dist/igcc_0.5.0~exp2_$(dpkg --print-architecture).deb"
ig++ -dumpfullversion
ig++ -std=c++17 program.cpp -o program
igcc-run ./program
IGCC_GCC=14 ig++ -std=c++17 program.cpp -o older
ig++-13 -dumpfullversion
```

`-std=` selects the language rules independently of the compiler. GCC 16 defaults to GNU C++20. Set the standard explicitly in projects which depend on an older default. Support for new language features follows [GNU's feature table](https://gcc.gnu.org/projects/cxx-status.html). A successful C++26 probe does not cover the whole standard.

`IGCC_GCC=13`, `14` or `15` and the versioned names delegate to that real installed compiler. These modes do not accelerate the older compiler. `IGCC_COMPAT_BIN` can point to an absolute directory with versioned binaries in a separately unpacked toolchain. A missing requested compiler returns 127. A versioned name takes precedence over `IGCC_GCC`. `IGCC_DISABLE=1` always selects the system compiler.

`igcc-run` prepends the private runtime directory to the library path for one command. Use it for executables that need a newer libstdc++, or for CMake projects with configure-time run tests. It does not add an RPATH to your binaries. Deploying an application to another machine still requires compatible runtime libraries.

```sh
CC=igcc CXX=ig++ igcc-run cmake -S . -B build-igcc -G Ninja \
  -DCMAKE_CXX_STANDARD=20 -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON \
  -DCMAKE_UNITY_BUILD=OFF
igcc-run cmake --build build-igcc -j4
igcc-run ctest --test-dir build-igcc --output-on-failure
```

Use a separate build directory per compiler. Rebuild PCH files, modules, compiler plugins and LTO objects for each major version. Matching C++ library ABI switches must be used on both sides of a binary interface. The mixed-object tests exercise a small interface across versions and both libstdc++ string ABIs. They do not guarantee that every pair of libraries is compatible.

Use `IGCC_CACHE=0` and `IGCC_PIPE=0` for direct measurements. The default linker is GCC's system linker. To use mold, install it and set `IGCC_LD=mold` or pass `-fuse-ld=mold`. The native GCC specs use linker state push/pop for the implicit atomic and exception libraries when mold is selected. This also works around [mold issue 1545](https://github.com/rui314/mold/issues/1545) in Debian 13. The system GCC and old-version selectors keep their original specs. See `man igcc` in the package for the remaining switches.

## Собрать и попробовать на Debian 13

Версия для разработки использует GCC 16.2.0 на amd64 и arm64. GCC 14 и Clang 19 нужны для сборки самого компилятора. Системные `gcc`, `g++` и библиотеки остаются на месте.

1. В свежей копии репозитория установи зависимости из первого блока. Команды сборки запускай без sudo. `JOBS` задаёт параллельность компиляции, `THINLTO_JOBS` ограничивает потоки оптимизатора при линковке. Для машины с четырьмя ядрами начни с 4 и 2.
2. `make release` собирает компилятор, пакет и архив соответствующих исходников. Только для пакета используй `make deb`. Обычный `make` собирает одну программу запуска. Каталог для промежуточных файлов задаёт `IGCC_WORK`. После смены настроек или исходников бери новый каталог без пробелов.
3. Для пересборки из готового архива перейди в распакованный каталог, выполни `sha256sum -c SHA256SUMS` и `bash rebuild`. Исходники и обучающие примеры лежат внутри. Профиль будет собран заново, поэтому совпадение хешей бинарников не обещаем.
4. Установи пакет своей архитектуры командой из раздела Try the package. Если уже установлен прежний igcc, сохрани его deb для отката. Проверяй версию командой `ig++ -dumpfullversion`. По умолчанию это GCC 16.2.0 с GNU C++20.
5. Чтобы собрать старый проект с правилами C++17, укажи `-std=c++17`. Чтобы вызвать именно G++ 13, используй `ig++-13` или `IGCC_GCC=13 ig++`. Аналогично работают версии 14 и 15. Для них нужен соответствующий установленный компилятор. Ускорения новой версии в этом режиме нет. Если нужной версии нет, получишь явную ошибку с кодом 127.
6. Для CMake используй отдельный каталог, как в примере выше. `igcc-run` помогает программе найти свежие библиотеки только на время запуска. Это полезно и для проверок CMake, когда конфигурация сама запускает собранный код. На машине, куда ты потом перенесёшь программу, потребуются совместимые библиотеки.
7. При смене версии пересобери PCH, модули, плагины GCC и объекты с LTO. На обеих сторонах интерфейса проверь настройку ABI libstdc++. Не смешивай без проверки библиотеки с разными значениями `_GLIBCXX_USE_CXX11_ABI`.
8. Для прямого сравнения используй `IGCC_CACHE=0 IGCC_PIPE=0` и одинаковый линковщик. По умолчанию остаётся системный. Для установленного mold задай `IGCC_LD=mold` или `-fuse-ld=mold`. Для GCC 16 в комплекте есть правило совместимости с mold из Debian 13. Другие переключатели описаны в `man igcc`.

Для отката удали только пакет `sudo apt remove igcc` или установи сохранённый предыдущий deb. Убери `/usr/lib/igcc/bin` из PATH, если добавлял его вручную.
