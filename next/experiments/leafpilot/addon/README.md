# Private C++ frontend package

This local Debian amd64 add-on lets a test project select a separate
`cc1plus` with an explicit compiler path. The package needs the original
`igcc (= 0.5.0~exp2)` installation. The selected frontend handles C++
translation. The existing GCC 16.2 driver still selects the assembler,
linker, headers and libraries. There are no changes to the default compiler,
services, alternatives, environment files or system libraries.

Build inside the private Debian environment as an ordinary user. Use the
candidate directory of a verified kit and a new output directory. The
candidate slot is always called `leaf`. The manifest identifies its recipe.
For a foldreuse kit, for example, run the following from this directory.

```sh
python3 -B package.py "$kit/leaf" "$out" --variant foldreuse --revision 1
```

The variant check accepts `leaf`, `foldreuse`, `combined` and `defer`.
The [collection experiment](../../heap/defer/) keeps lean expression folding
in both frontends and changes the collector in the candidate only. It can
use more memory on systems that report sufficient headroom. Both explicit
GGC parameters and limited environments retain ordinary collection.
Use a fresh
revision for each different package. The builder verifies the images and
shared library dependencies, calls `dpkg-deb`, extracts the result, checks
the exact file list, permissions and hashes, and compares the extracted
driver with the control in the [driver suite](../smoke.py). The package and
its SHA-256 file appear only after those checks. The package records the
recipe and frontend hash in `/usr/share/doc/igcc-leafpilot/build-info.json`.
This local test procedure does not prepare a release or its complete
corresponding source archive.

## Try it without installation

Set `out` to the new package directory and `project` to a test project.
The following run keeps all changes in a fresh directory and avoids PCH
and CMake compiler launchers. Use a project that honors those settings.

```sh
(cd "$out" && sha256sum -c ./*.deb.sha256)
trial=$(mktemp -d)
dpkg-deb -x "$out"/*.deb "$trial/prefix"
cxx="$trial/prefix/usr/lib/igcc-leafpilot/bin/ig++"
"$cxx" -print-prog-name=cc1plus
cmake -S "$project" -B "$trial/build" -G Ninja \
  -DCMAKE_CXX_COMPILER="$cxx" -DCMAKE_CXX_COMPILER_LAUNCHER= \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON
cmake --build "$trial/build" --parallel 2
ctest --test-dir "$trial/build" --output-on-failure
```

After testing, delete only the newly created `trial` directory. No package
was installed. If deliberately installed on a disposable Debian system,
select `/usr/lib/igcc-leafpilot/bin/ig++` in a separate build directory.
Use `sudo dpkg --remove igcc-leafpilot` to remove this add-on alone.
Remove its test build directory separately. Existing compiler choices
and projects retain their previous configuration.

## По-русски

Этот тестовый пакет для Debian amd64 добавляет отдельный `cc1plus` и
приватные имена `ig++` и `g++`. Сборка C++ использует выбранный фронтенд.
Драйвер, заголовки, библиотеки, ассемблер и линковщик остаются от
установленного `igcc (= 0.5.0~exp2)` и его окружения. В `/usr/bin`
ничего не меняется. В пакете нет скриптов установки и фоновых служб.

Для сборки пакета достаточно обычного пользователя внутри стенда.
В первой команде `kit` указывает на проверенную пару, `out` задаёт новый
каталог. Имя папки кандидата всегда `leaf`, вариант берётся из манифеста.
Выбери значение `--variant` по рецепту сборки и меняй номер ревизии при
смене содержимого. Сборщик проверит зависимости, распакует получившийся
deb, сверит файлы и повторит тесты драйвера против контрольной версии.
Для публикации потребуется отдельно подготовить полные соответствующие
исходники и материалы сборки.

Чтобы проверить пакет без установки, укажи путь к тестовому проекту в
`project` и выполни второй блок команд. Путь от `-print-prog-name=cc1plus`
должен находиться внутри `trial/prefix/usr/lib/igcc-leafpilot/libexec`.
После проверки можно удалить весь созданный каталог `trial`. Если пакет
был установлен в одноразовой системе, команда
`sudo dpkg --remove igcc-leafpilot` удалит это дополнение. Отдельную папку
тестовой сборки проекта можно удалить после завершения работы.
