# One digest for a frozen set of compiler inputs

`inputs.cc` rechecks the paths already recorded by the caller in a private,
externally frozen build. It has no index, network client, directory traversal
or cache across invocations. It cannot freeze the filesystem itself.
The caller still verifies the selected header contents, the original
commands and their search order, and eligibility of the resulting edit.

## Build and test

On Debian with `g++` and `libssl-dev`, run from this directory.

~~~sh
g++ -std=c++17 -O3 -DNDEBUG -Wall -Wextra -Werror inputs.cc -o inputs -lcrypto
IGCC_INPUTS_BINARY="$PWD/inputs" python3 -B test_inputs.py
~~~

For a local temporary test build, run `python3 -B test_inputs.py`. It uses
`CXX` or `c++` and the `libcrypto` pkg-config flags when available.
The independent Python oracle constructs the expected SHA-256 input bytes.
Large requests exercise complete and truncated path lists around 64,
128 and 256 KiB. The integration test uses the surrounding `regions`
Python modules, a temporary sealed store and two synthetic translation
units that observe different switches. It checks the exact hit set and
object/depfile pair against per-command validation. The fixture supplies
the command identities and compiler traces. No installed Qt is required.
Changing a single input can invalidate the entire group. The tests cover
this conservative outcome separately from an incorrect reuse.

## Protocol

The request consists of NUL-terminated byte strings. Send the literal
`igcc-inputs-1`, the absolute selected-header path and then each absolute
path in strict unsigned-byte order. Include the exact spelling of the
selected path once in the sorted list. A missing final NUL, an extra empty
field, a relative path, a duplicate or an out-of-order element causes refusal.

Success returns status 0 with exactly 64 lowercase hex digits and one LF
on stdout. Refusal returns status 1 and no diagnostic or partial result.
The caller must check both status and format.

OpenSSL EVP hashes a stream starting with `igcc-inputs-1` and a NUL,
then the selected path, then the ordered records below. Numbers are unsigned
64-bit big-endian words, with signed fields represented modulo 2⁶⁴.
Strings are length in bytes followed by the exact bytes, without a NUL.

| Entry | Record after its length-prefixed original path |
|---|---|
| Missing name | `N` for ENOENT or `T` for ENOTDIR |
| Directory | `D`, metadata and length-prefixed realpath |
| Selected header or alias by device and inode | `S`, metadata and length-prefixed realpath |
| Other regular file, including the main source | `F`, metadata, length-prefixed realpath, size, mtime seconds, mtime nanosecond field, 32 raw SHA-256 bytes |

Each tag occupies a single byte. Metadata fields are mode, uid, gid,
device and inode, in that order. File content digests include every byte,
including any BOM. The selected file must be regular with exactly one hard
link. Its size, timestamps and bytes deliberately do not enter the group
digest. A selected file with a UTF-8 BOM or `__TIMESTAMP__` causes refusal.
A distinct regular file with the same content as the selected file, after
removing at most one leading UTF-8 BOM from the other file, also causes
refusal. A duplicate is detected by comparing byte length and SHA-256.

Each regular input must be at most 64 MiB. The reader checks the opened
descriptor before and after reading, the exact byte count, EOF and the
post-read path. It compares metadata, link count, size, mtime and ctime
at nanosecond precision for these stability checks. It follows symbolic
links and checks the canonical path against the original stat. Unsupported
types, other lookup errors, and the byte sequences `.incbin`, `.include `
(with a trailing space) or `pragma GCC dependency` cause refusal. These
conservative exclusions mirror the batch reader. Its additional checks
on dependency coverage, primary inputs and path roles still belong to
the caller. There is no way to recover those roles from this union of paths.

## По-русски

Проверяющий процесс получает только заранее перечисленные абсолютные
пути. Предполагается, что вызывающая сторона зафиксировала приватную копию
дерева на всё время проверки и использования результата. Выбранный
заголовок проверяется отдельно. Изменение только его байтов и времени
допускается между вызовами, замена файла с другим inode меняет подпись.
Для остальных обычных файлов, включая основную единицу трансляции,
учитываются все байты, размер и время модификации. Любой отказ означает,
что использовать быстрый путь по этой подписи нельзя.

В тесте с двумя синтетическими единицами трансляции каждая использует свой
флаг. Проверяем точный набор попаданий и содержимое каждой возвращаемой
пары из объекта и файла зависимостей. Даже при совпадении размера и
времени изменения файла подмена байтов должна отменить повторное
использование. Замена одного файла может отменить попадания всей группы.
