# igcc-archive · optional CMake helper

**Recreate a static C++ library and its symbol index in one pass.** On a compatible library, the next link sees an ordinary self-contained GNU archive. This experimental Debian 13 amd64 package works with GCC or igcc. [По-русски](#по-русски)

### Try it

Download the deb and matching `.sha256` file. Close any builds in progress. From the download directory run

~~~sh
sha256sum -c igcc-archive_0.5.1.ar1_amd64.deb.sha256 &&
  sudo apt install ./igcc-archive_0.5.1.ar1_amd64.deb
~~~

From your trusted project's root, use a new build directory. Keep the same compiler and build type as your ordinary build. If your normal configure already sets `CMAKE_PROJECT_INCLUDE`, leave it in place and use a separate test project first.

~~~sh
cmake -S . -B build-ar1 -G Ninja -DCMAKE_BUILD_TYPE=Debug \
  -DCMAKE_AR=/usr/bin/ar -DCMAKE_RANLIB=/usr/bin/ranlib \
  -DCMAKE_PROJECT_INCLUDE=/usr/share/igcc-archive/igcc-archive.cmake
ninja -C build-ar1 -t commands | grep 'igcc-archive/create'
cmake --build build-ar1 -j2
ctest --test-dir build-ar1 --output-on-failure
~~~

With igcc, add `-DCMAKE_C_COMPILER=igcc -DCMAKE_CXX_COMPILER=ig++` to the first configure and use `igcc-run` before CMake and CTest. With igcc-lab, add the same `CMAKE_PROJECT_INCLUDE` option to the first configure of your separate lab build and run your usual checked edit session.

### What to expect

* Only static archives on the standard CMake/Ninja GNU C++ path are affected. Shared libraries and executables still use your linker. If the grep finds no relevant command, this experiment is unlikely to help.
* Start with ordinary, local, non-LTO objects without custom archive flags. The native writer creates a **new** file and takes paths only. To compare the default and experimental recipe, save the resulting `.a`, rebuild the same objects at the same paths with the other recipe, and use `cmp`. Debug objects in different build directories can differ even with the same compiler.
* The writer accepts at most 4096 plain ELF64 little-endian objects and a 32-bit symbol index. Object size is capped at 512 MiB. Unsupported shapes such as plugin objects go to GNU ar. Empty libraries and Ninja response files also use GNU ar. Complex toolchains, IPO, non-default archive rules and other generators are outside the test. Use trusted inputs and a directory owned by you. Never change input objects while the command runs.
* `igcc-archive` has the form `igcc-archive NEW.a one.o two.o`. It is not a replacement for `ar`, `gcc-ar` or `ranlib`. To require native handling in a direct test, put `--native` before the archive path. Exit 125 means that shape was declined. No change is made to the system compiler, the system archiver or linker.
* To roll back, return to the original build directory. Remove the package with `sudo apt remove igcc-archive` when no build still references its CMake file.

### Rebuild the package

The corresponding source is both a download and `/usr/share/doc/igcc-archive/source.tar.xz` in the package. On a Debian 13 amd64 machine with g++-14, binutils, dpkg, tar, xz-utils and coreutils, extract the verified archive in an empty directory and enter `igcc-archive-0.5.1-ar1`. As an ordinary user run

~~~sh
sha256sum -c SHA256SUMS
bash next/experiments/archive_index/debian/build ../new-output
~~~

## По-русски

**При изменении одного файла статическую библиотеку и индекс символов можно записать за один проход.** Для подходящей цели линковщик получает обычный самостоятельный архив GNU. Это экспериментальное дополнение для Debian 13 amd64. Оно работает с GCC и igcc.

Скачай deb и файл `.sha256` в одну папку. Закрой текущие сборки и в этой папке выполни

~~~sh
sha256sum -c igcc-archive_0.5.1.ar1_amd64.deb.sha256 &&
  sudo apt install ./igcc-archive_0.5.1.ar1_amd64.deb
~~~

В корне доверенного проекта создай отдельную папку сборки. Сохрани привычный компилятор и тип сборки. Если проект уже задаёт `CMAKE_PROJECT_INCLUDE`, оставь его как есть и проверь дополнение на отдельном примере.

~~~sh
cmake -S . -B build-ar1 -G Ninja -DCMAKE_BUILD_TYPE=Debug \
  -DCMAKE_AR=/usr/bin/ar -DCMAKE_RANLIB=/usr/bin/ranlib \
  -DCMAKE_PROJECT_INCLUDE=/usr/share/igcc-archive/igcc-archive.cmake
ninja -C build-ar1 -t commands | grep 'igcc-archive/create'
cmake --build build-ar1 -j2
ctest --test-dir build-ar1 --output-on-failure
~~~

Для igcc добавь при первой настройке `-DCMAKE_C_COMPILER=igcc -DCMAKE_CXX_COMPILER=ig++`. Перед CMake и CTest указывай `igcc-run`. При работе с igcc-lab добавь этот же параметр `CMAKE_PROJECT_INCLUDE` при создании отдельного каталога сборки и начни с сеанса с проверкой.

* Ускоряются только статические библиотеки, собираемые стандартным правилом GNU C++ в CMake и Ninja. Исполняемые файлы и динамические библиотеки по-прежнему обрабатывает выбранный тобой линковщик. Если команда grep ничего полезного не показала, в этом проекте выигрыш маловероятен.
* Для начала возьми обычные объектные файлы без LTO и собственных флагов архиватора. Чтобы проверить результат, сохрани исходную `.a`, собери её из тех же объектов по тем же путям другим способом и сравни через `cmp`. В разных папках сборки отладочная информация может различаться.
* Программа рассчитана на новый архив и не более 4096 объектов ELF64 little-endian с 32-битным индексом символов. Ограничение на размер одного объекта составляет 512 МиБ. Неподдерживаемые форматы, пустые библиотеки и файлы аргументов Ninja обрабатывает GNU ar. Сложные наборы инструментов, IPO, нестандартные правила архивирования и другие генераторы выходят за пределы этого опыта. Работай со своими файлами в своей папке и не меняй их во время сборки.
* Прямой вызов выглядит так `igcc-archive NEW.a one.o two.o`. Не подставляй программу вместо `ar`, `gcc-ar` или `ranlib`. Для строгой проверки укажи `--native` перед именем архива. Код 125 означает отказ от ускоренного способа. Системные инструменты останутся на месте.
* Для отката вернись в прежнюю папку сборки. Когда ссылка на CMake-файл уже не нужна, выполни `sudo apt remove igcc-archive`.

Исходники доступны отдельно и внутри пакета в `/usr/share/doc/igcc-archive/source.tar.xz`. Для пересборки на Debian 13 amd64 понадобятся g++-14, binutils, dpkg, tar, xz-utils и coreutils. Распакуй проверенный архив в пустую папку, перейди в `igcc-archive-0.5.1-ar1` и выполни от обычного пользователя

~~~sh
sha256sum -c SHA256SUMS
bash next/experiments/archive_index/debian/build ../new-output
~~~
