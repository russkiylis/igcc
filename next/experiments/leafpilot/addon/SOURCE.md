# Offline source bundle for the private C++ pilot

This is a local build recipe for Debian 13 amd64. A filename containing
`_plan_` identifies a rehearsal with no associated binary and no BOLT
post-processing of the pilot. A bundle made with `--kit` and `--deb`
additionally records the exact tested candidate, package checksum and any
post-link profiles. Neither command publishes files.

## Assemble from the repository

Use the original release archive
`igcc_0.5.0~exp2_amd64_source.tar.xz`. Set `base` to its path. Each output
directory must be new. Run from `next/experiments/leafpilot/addon`.

```sh
python3 -B source.py "$base" "$preview" --plan --variant foldreuse
python3 -B source.py "$base" "$out" --kit "$kit" --deb "$deb" --variant foldreuse --revision 1
```

The second command requires the same isolated Debian environment used for
the package tests in `next/experiments/leafpilot/addon/README.md`.
Use the actual variant, package revision,
kit root and package path. The assembler checks the release archive hash,
all internal checksums, the normal GCC build inputs and an explicit list
of additional scripts. It verifies the kit, profile files and extracted
package before copying the build information. Only source files, scripts,
notices, build metadata and profiles are archived. The output is reread
and compared against every staged file.

## Contents and rebuild

- `distfiles/` contains the full GCC 16.2 source distribution, JsonCpp
  1.9.6 and libpng sources. The GCC archive is left compressed.
- `src/`, `next/patches/`, `next/packaging/` and `next/tools/` carry the
  exp2 driver, patches, installation and compiler build recipes.
  `exp2-rebuild`, `exp2-build-info`, `exp2-binary.sha256` and `versions.txt`
  describe the original base build.
- `next/lab/prepare` builds the native GCC tree. The pilot includes the
  exact generators for lookup, folding, the combined frontend and deferred collection,
  plus driver staging, package checks and the BOLT recipe.
- `profiles/` holds the base execution and layout profiles. A post-link
  kit adds `profiles/pilot/base.fdata` and `profiles/pilot/leaf.fdata`.
  Shared layouts reuse the common profile. Per-image layouts replay the
  corresponding profile for each image. To retrain, extract the supplied
  JsonCpp tarball with one leading component removed and use
  `bolt.py --train` with that tree and the original `cc1plus.fdata`.
- `pilot.conf` names the variant, package revision and layout mode. A
  binary-bound archive includes `build-info.json`, `pilot-images.json`
  and `binary.sha256`.
  Generated code, compiler layout and package hashes can vary with build
  paths, compiler versions and tool settings.

Extract to an absolute path without whitespace or shell metacharacters.
Start with the matching `igcc (= 0.5.0~exp2)` installed and the Debian
build dependencies from `next/BUILD.md`, including GCC 14, Clang/LLVM 19,
LLD and BOLT 19, Python 3.11 or newer, CMake, Ninja and dpkg. Use a regular
user and enough space for a GCC build. From the extracted root run

```sh
sha256sum --quiet -c SHA256SUMS
JOBS=2 bash rebuild
```

For the `defer` recipe the default is two parallel jobs. Set `JOBS` from 1 to 12 to match the memory available for the GCC build. This variable affects the build of the compiler itself. It does not set the parallelism of future projects.

A fresh `build/` is created. Set `IGCC_PILOT_WORK` to use another new
directory. The script prepares the compiler, regenerates the matched
images, replays the chosen layout and executes the extracted-package
smoke test. Find the local deb and checksum in the work directory under
`dist/`. Building the pilot does not install it. The Qt benchmark sources
and machine-specific logs are excluded. They are unnecessary to build
the package. Before any distribution, check the matching binary, the full
rebuild, all applicable notices and the availability of corresponding
sources together.

## Check BOLT separately

To isolate the post-link step, keep the exact original pair **before** BOLT.
Set `untuned` to that kit and `replay` to a new absolute path. From the
extracted root of an archive built with per-image training, run

```sh
sha256sum --quiet -c SHA256SUMS &&
python3 -B next/experiments/leafpilot/bolt.py "$untuned" profiles/cc1plus.fdata \
  "$replay" --replay profiles/pilot &&
cmp pilot-images.json "$replay/manifest.json"
```

For a shared layout, replace the Python command with
`python3 -B next/experiments/leafpilot/bolt.py "$untuned" profiles/pilot/base.fdata "$replay"`.
The script verifies the input and output binaries, both profiles and the
driver's selected paths. The final comparison also checks their hashes
against the archived manifest, including the BOLT executable hash. With
the original post-linked kit still available as `tested`, compare directly

```sh
for side in base leaf
do
  cmp "$tested/$side/libexec/cc1plus" "$replay/$side/libexec/cc1plus" || exit 1
done
```

A match covers BOLT and stripping for those inputs only. Rebuilding a new
GCC tree is a separate test. The plan archive has no post-link manifest.

## По-русски

Архив с `_plan_` в имени служит для репетиции. У него нет сопоставленного
deb, а стадия BOLT для тестового фронтенда пропущена. Второй способ
создания архива требует точных путей к испытанному комплекту и deb.
Сборщик сверяет базовый архив exp2 и его содержимое, вариант компилятора,
комплект и распакованный пакет. Для варианта с BOLT сохраняются оба профиля.

Полный исходный GCC лежит в `distfiles/gcc-16.2.0.tar.xz`. В архив также
входят патчи, генераторы, исходный драйвер, профили, лицензии и скрипты
воспроизведения. Для сборки нужен Debian amd64 с установленным igcc exp2
и зависимостями из `next/BUILD.md`. Распакуй архив в путь без пробелов,
проверь `SHA256SUMS` и запусти `JOBS=2 bash rebuild` от обычного пользователя.
В варианте `defer` для сборки самого компилятора можно выбрать от 1 до 12 заданий. По умолчанию их два. Параллелизм будущих проектов задаётся отдельно.
Результат появится в `build/dist`. Расположение папок и версии инструментов
могут менять байты бинарника. Установка и публикация не выполняются.

Раздел выше позволяет отдельно проверить BOLT по сохранённым профилям.
Понадобится исходная пара бинарников до BOLT. Сверь манифест с архивом
и, если сохранил исходный результат, побайтно сравни оба образа через
`cmp`. Это проверка последнего этапа при фиксированных входных данных.
