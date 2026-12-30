# Empty ELF members in static libraries

**The trial writer reproduced 37 of 37 packaged archives byte for byte.** The [original writer](../../../compiler/experimental/archive.cc) reproduced 17 and declined the other 20 in strict mode. The [patch](empty.patch) only applies to a temporary copy. The installed ar1 package stays unchanged. [По-русски](#по-русски)

| Local Debian package | Members | Without a symbol table | Original matches | Trial matches |
|---|---:|---:|---:|---:|
| igcc 0.5.0~exp2 amd64 | 1,413 | 138 | 9/18 | 18/18 |
| igcc 0.5.0~exp2 arm64 | 1,437 | 154 | 7/17 | 17/17 |
| libssl-dev 3.5.10-1~deb13u1 amd64 | 1,110 | 19 | 1/2 | 2/2 |

Both copies of libstdc++.a have nine members without a symbol table among 199 objects. Each original index points only to members with a table. The trial retains all members in order and adds no symbols for the empty ones. Across all libraries this checks 3,960 objects, 66,780 index entries and 73,849,360 archive bytes. The references are the packaged archives. No timing or Qt build was performed.

### Accepted shape

The exception requires a regular ELF64 little-endian x86-64 or AArch64 relocatable without SHT_SYMTAB. The code checks section names, types, flags, links and sizes. The mandatory sections are empty .text, .data, .bss and .note.GNU-stack plus the section name table .shstrtab. Only .comment and .note.gnu.property may be added. Dynamic symbols, extended symbol section indices, recognized LTO markers and unknown layouts still require ordinary handling. If the entire archive would have no public definitions, strict mode returns 125 before creating a file. Normal mode keeps the original GNU ar fallback. Use trusted, immutable inputs only.

### Reproduce

From the repository root, use Python 3.11 or later. The first command checks the [report](report.json), its [checksum](report.sha256), input identities and totals offline. The second needs patch and a C++17 compiler, builds both writers in a temporary directory and exercises synthetic objects. Set CXX to select the compiler. Seven checks passed on macOS. The eighth runs an independent GNU ar qcsD comparison and the actual fallback when /usr/bin/ar is GNU ar.

~~~sh
python3 -IB next/experiments/archive_empty/survey.py
python3 -IB next/experiments/archive_empty/test_empty.py -v
~~~

To check all bytes again, point PKGS at a local directory containing these three files or pass their individual paths. No download, extraction into the repository or installation is required. The script verifies all three SHA-256 digests before reading their libraries. It never executes packaged code. A null base digest means the original writer declined the input without producing a file.

~~~sh
python3 -IB next/experiments/archive_empty/survey.py --debs \
  "$PKGS/igcc_0.5.0~exp2_amd64.deb" \
  "$PKGS/igcc_0.5.0~exp2_arm64.deb" \
  "$PKGS/libssl-dev_3.5.10-1~deb13u1_amd64.deb"
~~~

## По-русски

**Опытная версия побайтно воспроизвела все 37 архивов из трёх локальных пакетов Debian.** Исходная версия в строгом режиме воспроизвела 17 и отклонила 20. [Патч](empty.patch) применяется к временной копии исходника. Установленный ar1 остаётся без изменений.

В каждой из двух библиотек libstdc++.a у девяти из 199 объектов отсутствует таблица символов. На эти объекты нет ссылок в исходном индексе. Архиватор сохраняет их содержимое и порядок, пропуская только добавление символов в индекс. Всего проверено 3 960 объектов, 66 780 записей индекса и 73 849 360 байт архивов. Эталонами служили готовые библиотеки из пакетов. Сборку Qt и замеры скорости здесь не проводили.

**Границы применения.** У объекта без таблицы символов должны быть пустые секции .text, .data, .bss и .note.GNU-stack, а также таблица имён секций .shstrtab. Из дополнительных секций разрешены только .comment и .note.gnu.property. Проверяются типы, флаги, ссылки и размеры. Динамическая таблица символов, расширенные индексы секций, признаки LTO и другие структуры приводят к отказу. Если во всей библиотеке нет публичных определений, строгий режим возвращает код 125 без создания архива. В обычном режиме сохраняется переход к GNU ar.

**Проверка.** [Первая команда](#reproduce) проверяет отчёт и контрольные суммы без пакетов. Вторая собирает обе версии и проверяет их на небольших примерах. Нужны Python 3.11 или новее, patch и компилятор C++17. На Mac прошли семь тестов. Восьмой проверяет фактический переход к GNU ar и сравнивает результат с ar qcsD при наличии GNU ar в /usr/bin/ar.

Для полной проверки укажи в третьей команде пути к трём локальным пакетам. Скрипт сначала сверяет их SHA-256. Он не скачивает файлы и не запускает код из пакетов. Значение null в поле base означает отказ исходной версии без создания архива.
