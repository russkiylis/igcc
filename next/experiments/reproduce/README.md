# Rebuild the lab4 Debian package byte for byte

**A fresh build from the [published source archive](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab4) produced the same amd64 package as the release.** The five C++ compiler images and all 798 object files compared in the native GCC build directory also matched. We used the same Debian userspace, the same host and the same paths inside a new filesystem. [По-русски](#по-русски) · [Hashes](results/comparison.json)

| Compared with the release | New work path | Same internal paths |
|---|---:|---:|
| Identical object files under `native/optimized/gcc` | 796 / 798 | 798 / 798 |
| Identical compiler images, including the final BOLT layout | 0 / 5 | 5 / 5 |
| Identical package SHA-256 | No | Yes |

The first [independent rebuild](../../debug/results/rebuild.json.gz) passed the behavior checks. Its installed files differed in `cc1plus` and the build information. GCC's `checksum-options` file contained absolute paths to the training profile and the ThinLTO cache. Only `cc1-checksum.o` and `cc1plus-checksum.o` differed in the 798-object comparison. Replacing the two path prefixes **in memory for comparison** made the options agree. Other stages can also record paths. We did not change the generated files, the source archive or the published package.

The [isolated build](isolate) starts with an empty output directory. It mounts the toolchain read-only, extracts the archive, checks 116 input hashes, runs tests, and uses the [original build steps](lab4) with two jobs. No object files or ThinLTO cache from the first build are mounted. The final check uses the binary digest in the archive.

## Check or repeat

The quick check reads the saved evidence and needs Python 3.11 or later.

```sh
cd next/experiments/reproduce
python3 -B test_reproduce.py
python3 -B verify_reproduce.py
```

For a new build, use Linux amd64 with unprivileged user namespaces and Bubblewrap. Supply an existing private, merged-/usr Debian 13 root with [igcc exp2](https://github.com/russkiylis/igcc/releases/tag/v0.5.0-exp2), the [build tools](../../BUILD.md), LLVM 19 including BOLT, Python and `libssl-dev`. Use a disposable root without personal files. The build reads its `usr`, `etc` and `var`. Run as an ordinary user from this directory.

```sh
bash isolate "$DEBIAN_ROOT" "$DOWNLOADS/igcc-lab_0.5.1.lab4_amd64_source.tar.xz" "$NEW_DIRECTORY"
sha256sum "$NEW_DIRECTORY"/work/debug-p1/*~lab4_amd64.deb
```

Expected SHA-256 for the package is `1e747715791aec17583a331bf5791e64506907b7a805fcca84b37fde7f178684`. A different toolchain, CPU or filesystem layout can change the output. The script does not install the package or delete its output. [compare.py](compare.py) is for a three-tree investigation with the original build, an ordinary rebuild and the fixed-path build.

## По-русски

**Из [архива исходников lab4](https://github.com/russkiylis/igcc/releases/tag/v0.5.1-lab4) удалось заново получить тот же пакет для amd64 байт в байт.** Совпали все пять сборок `cc1plus`, 798 объектных файлов в каталоге `native/optimized/gcc` и контрольная сумма итогового `.deb`. Повтор провели на том же ПК с теми же инструментами Debian в новой рабочей папке.

| Сравнение с релизом | Другой путь сборки | Исходные пути внутри изолированной среды |
|---|---:|---:|
| Совпало объектных файлов GCC | 796 из 798 | 798 из 798 |
| Совпало сборок `cc1plus` | 0 из 5 | 5 из 5 |
| Пакет совпал байт в байт | Нет | Да |

Первый независимый повтор прошёл тесты. Среди 25 устанавливаемых файлов различались `cc1plus` и сведения о сборке. В `checksum-options` GCC записал абсолютные пути к профилю и кешу ThinLTO. В первом сравнении из 798 файлов отличались только `cc1-checksum.o` и `cc1plus-checksum.o`. При замене двух префиксов в памяти параметры совпали. Пути могут влиять и на следующие этапы. Созданные файлы, архив и релиз остались без изменений.

[Сценарий](isolate) создаёт пустую рабочую папку, подключает инструменты только для чтения, проверяет 116 входных файлов и заново собирает компилятор в два потока. Объекты и кеш ThinLTO из прошлой сборки ему недоступны. В конце сценарий проверяет контрольную сумму пакета из архива.

Команды выше можно выполнить из каталога этого опыта. Первые две проверки читают сохранённые данные и требуют Python 3.11 или новее. Для сборки понадобятся Linux amd64 с пользовательскими пространствами имён, Bubblewrap и отдельная подготовленная Debian 13 с объединённым `/usr`, пакетом igcc exp2, [инструментами сборки](../../BUILD.md), LLVM 19 с BOLT и `libssl-dev`. Запускай от обычного пользователя. `DEBIAN_ROOT` указывает на корень отдельной среды без личных файлов, `DOWNLOADS` на каталог с архивом, `NEW_DIRECTORY` на ещё не созданную рабочую папку. Сценарий оставит её для проверки, пакет устанавливать не будет. Совпадение на другом процессоре или с другими версиями инструментов пока не проверяли.
