# Distribution and licensing

Original igcc contributions are available under the **GNU General Public License, version 3 or any later version** (`GPL-3.0-or-later`), unless a file states otherwise. See [LICENSE](LICENSE). [COPYING](COPYING) carries the same text for the existing packaging scripts. Copyright in contributions stays with the respective authors.

## GCC 16 development packages

The 0.5.0 experimental packages use [GNU GCC 16.2.0](https://gcc.gnu.org/releases.html) with [igcc's changes](next/PORTING.md), matching headers, toolchain utilities and private runtime libraries. The original GNU archive contains the source notices, [GPLv3](https://github.com/gcc-mirror/gcc/blob/releases/gcc-16.2.0/COPYING3) and [GCC Runtime Library Exception](https://github.com/gcc-mirror/gcc/blob/releases/gcc-16.2.0/COPYING.RUNTIME). The exception applies only to the covered files under its stated terms. Training archives for libpng and jsoncpp retain their own licenses.

Match each `igcc_VERSION_ARCH.deb` in this series to `igcc_VERSION_ARCH_source.tar.xz`. See [rebuilding from source](next/BUILD.md). The bundled profiles are specific to the architecture. GCC 13, 14 and 15 compatibility modes invoke separately installed drivers.

## Earlier Debian GCC 14 packages

- The launcher, build scripts and changes to GCC are part of igcc. The packages include modified GCC C and C++ compiler executables built from Debian `gcc-14-source 14.2.0-19`. The [patches](patches/README.md), [package history](packaging/changelog) and [reports](releases/) describe the changes. igcc is an independent project.
- GCC and the sources distributed with it retain their upstream copyright notices, licenses and exceptions. See the [GCC license](https://gcc.gnu.org/onlinedocs/gcc/Copying.html), the files in the supplied Debian sources, and `/usr/share/doc/igcc/copyright` in the installed compiler package. Separately licensed training inputs, examples and third-party material retain their own terms.
- The [GCC Runtime Library Exception 3.1](https://github.com/gcc-mirror/gcc/blob/releases/gcc-14.2.0/COPYING.RUNTIME) applies under its stated conditions to files carrying that exception. It is not a blanket exception for igcc or GCC itself. The compiler package relies on the system headers and runtime libraries.
- The five additional benchmark projects and the Qt checkouts are fetched separately from their upstreams. Their license terms remain with those projects. No copies of those source trees are bundled in the Git repository.

## Matching source for the earlier packages

The [releases](https://github.com/russkiylis/igcc/releases) provide source archives alongside the Debian packages at no charge. Choose the archive on **the same release page** as your binary. GitHub's automatic repository snapshots omit the full Debian GCC sources and training data.

| Binary | Corresponding source |
|---|---|
| `igcc_VERSION_amd64.deb` | `igcc_VERSION_amd64_source.tar.gz` |
| `igcc_VERSION_arm64.deb` | `igcc_VERSION_source.tar.gz` |
| Optional `igcc-log`, `igcc-pilot` or historical `igcc-lab` | `NAME_VERSION_source.tar.gz` for the matching tool |

Compiler archives include the upstream Debian sources and patches, igcc changes, build and installation scripts, training inputs and profiling data. Instructions for rebuilding are in [amd64](docs/AMD64-BUILD.md) and [arm64](docs/BUILD.md). For redistribution, keep the applicable notices, licenses, changes and corresponding sources available as required by the applicable terms, including [GPLv3 sections 5 and 6](https://gcc.gnu.org/onlinedocs/gcc/Copying.html).

The public Git history uses a GitHub noreply address. Personal paths in three historical documents and owner metadata in profile archives were removed before publication. Compiler source files and released binary packages are unchanged. The [verification map](releases/public-sources.json) relates the original lab records to the public snapshots. Use each release’s own `SHA256SUMS` when downloading.

---

# Условия распространения

В экспериментальных пакетах 0.5.0 используются GCC 16.2.0, его заголовки и отдельные библиотеки времени исполнения. Для файла `igcc_VERSION_ARCH.deb` бери `igcc_VERSION_ARCH_source.tar.xz` той же версии и архитектуры. В нём лежат архив GNU с лицензиями, изменения igcc, сценарии сборки, исходники для обучения и профили. [Инструкция по пересборке](next/BUILD.md).

Собственный код igcc распространяется на условиях **GNU GPL версии 3 или любой следующей** (`GPL-3.0-or-later`), если в конкретном файле не указано иное. Полный текст находится в [LICENSE](LICENSE). В [COPYING](COPYING) хранится тот же текст для сборочных сценариев.

В ранних пакетах серии 0.4 и ниже есть изменённые компиляторы C и C++ из Debian `gcc-14-source 14.2.0-19`. Исходные лицензии и уведомления GCC, библиотек и материалов для профилирования сохранены. Описание изменений смотри в [патчах](patches/README.md) и [истории пакета](packaging/changelog). При установке уведомления доступны в `/usr/share/doc/igcc/copyright`. Исключение GCC для библиотек времени исполнения действует только там, где оно явно предоставлено, и на перечисленных в нём условиях.

Полные исходники скачиваются бесплатно со страницы [соответствующего релиза](https://github.com/russkiylis/igcc/releases). Таблица выше показывает имена архивов. В автоматически создаваемом архиве GitHub нет полного дерева Debian GCC. При повторном распространении сохрани применимые лицензии, уведомления, описание изменений и доступ к соответствующим исходникам.

В публичной истории использован адрес GitHub noreply. В документации скрыты домашние пути, в служебных полях архивов профилей убраны имена локальных пользователей. Код компилятора и байты пакетов сохранены. [Таблица соответствия](releases/public-sources.json) связывает исторические проверки с публичными файлами. Для загрузки используй суммы из своего релиза.
