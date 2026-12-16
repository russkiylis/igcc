# Five projects, three compilers, three machines

**Measure a clean build and run a smoke test before discarding its binaries.** The same pinned sources go through GCC, igcc and Clang. Each trial has a fresh source tree, build directory, home and temporary files. The runner preserves verbose logs, a hash per object and GNU time reports. [Verified results](../../releases/0.4.0/fleet/)

| Project | Scope and check |
|---|---|
| [oneTBB 2022.2.0](https://github.com/uxlfoundation/oneTBB/tree/v2022.2.0) | Task scheduler, allocator and proxy. Check a parallel sum and the runtime interface. |
| [Protobuf 21.12](https://github.com/protocolbuffers/protobuf/tree/v21.12) | Libraries and protoc. Generate and compile C++, verify wire bytes and a truncated message. |
| [OpenSSL 3.5.4](https://github.com/openssl/openssl/tree/openssl-3.5.4) | Standard release `build_sw` with static and shared libraries. Run the local CLI and verify the loaded library version. |
| [FFmpeg 7.1.1](https://github.com/FFmpeg/FFmpeg/tree/n7.1.1) | Native codecs, ffmpeg and ffprobe. Generate 1,000 PCM samples and probe the WAV. No external codecs, network, ffplay or x86asm. |
| [OpenCV 4.11.0](https://github.com/opencv/opencv/tree/4.11.0) | Eleven modules including core, imgproc, features2d, calib3d, stitching and video. Bundled PNG and zlib. Smoke test includes a PNG round trip. No DNN or extra CPU dispatch variants. |

On the Ryzen, a small transfer of existing Qt logs overlapped the first GCC oneTBB build. Treat the four-second sample as particularly sensitive to background activity. A [separate replay](paths.py) recompiles only differing objects with system GCC at the original igcc paths. It is outside the timing and leaves the original hashes in the table. CMake projects must reproduce the original plan. The Make projects compare complete compiler arguments. OpenCV needs its generated OpenCL headers even with OpenCL disabled. OpenSSL records the original compiler invocation in its generated build information.

~~~sh
for project in protobuf opencv ffmpeg openssl
do
  python3 -B bench/fleet/paths.py pc "releases/0.4.0/fleet/pc/$project-paths.json" --project "$project"
done
~~~

This verifies saved evidence offline. On a matching trusted original stand use a new output file and append `--replay /absolute/result/dir /absolute/archives` to run the checks. The temporary directory must no longer exist. The script creates it at the path from the log and removes only the new copy.

## Repeat on Debian 13

Use an ordinary account and an isolated Linux build directory without spaces. Requires Python 3.13, GNU time, Perl, make, CMake 3.31, Ninja, pkg-config, mold, GCC/G++ 14, igcc 0.4.0 and Clang 19. Keep the [source archives](sources.json) on an SSD. On a connected machine, provide an empty directory for the archives.

~~~sh
python3 -B bench/fleet/fetch.py /path/to/archives
~~~

Transfer those archives to the builder if necessary. Run from this checkout. The destination must be new. The helper refuses root and requires 5 GiB free before each trial. Reserve additional space for the largest build. Configure, compilation and smoke checks have separate timers. Each disposable directory is removed on success and on handled errors. A forcibly killed process can leave an incomplete tree.

~~~sh
python3 -B bench/fleet/run.py /path/to/archives /path/to/new-run -j4
python3 -B bench/fleet/report.py
~~~

By default the first command builds all five projects with all three compilers. Restrict it with `--project protobuf` or `--driver igcc`. `--offset 1` rotates the initial driver, and each following project rotates it again. The second command checks **committed evidence**, independent of the new local run. `report.py --collect` is for maintainers importing results from the three known machines. Do not publish unreviewed logs.

The CMake builds use release configurations with `-O0 -DNDEBUG` and mold. FFmpeg sets target `-O1`. OpenSSL uses its normal release flags. The Make projects keep the system linker. PCH, unity and the compiler object cache are disabled. An empty build directory does not flush the OS page cache. A single time is an observation. Compare within one row, under matching options. Similar flags do not guarantee identical optimization across compiler families.

---

# Пять проектов, три компилятора, три машины

**Сценарий измеряет сборку с нуля, запускает короткую проверку и освобождает место.** SHA-256 исходников и ревизии закреплены в [манифесте](sources.json). У каждого запуска собственные исходники, домашний каталог и кэш. Сохраняются команды, время, расход памяти, хеши объектов и результат проверки. [Проверенные замеры](../../releases/0.4.0/fleet/)

- **oneTBB** проверяет потоки, работу аллокатора и параллельную сумму.
- **Protobuf** собирает библиотеки и protoc, генерирует C++ и проверяет байты сообщения.
- **OpenSSL** собирает штатную цель `build_sw` и сверяет версии программы и загруженной библиотеки.
- **FFmpeg** создаёт WAV и проверяет его через ffprobe. Отключены внешние кодеки, сеть, ffplay и x86asm.
- **OpenCV** собирает 11 модулей с PNG и zlib, проверяет операции над изображениями. DNN и дополнительные варианты диспетчеризации CPU отключены.

Положи архивы на SSD первой командой выше. Сборку запускай от обычного пользователя в отдельном каталоге Linux без пробелов. Для каждого испытания нужен запас места. Время подготовки и проверки записывается отдельно, в сравнении учитывается только сборка. При штатном завершении и обработанной ошибке временное дерево удаляется. При принудительной остановке каталог может остаться.

Для CMake выбраны `-O0 -DNDEBUG` и mold. У FFmpeg целевой код с `-O1`, у OpenSSL штатный Release, обе сборки Make используют системный линковщик. Отключены PCH, unity и кэш объектов. Страничный кэш ОС сохраняется. Сопоставляй времена в пределах одной строки. Время одного запуска может зависеть от фоновой нагрузки и порядка компиляторов. На Ryzen первая четырёхсекундная сборка oneTBB с GCC пересеклась с копированием журналов Qt. Выигрыш на таком коротком запуске особенно чувствителен к фону.

Скрипт [paths.py](paths.py) заново компилирует системным GCC только различавшиеся объекты в тех же каталогах и с такими же сгенерированными входами, как у igcc. Для CMake сверяем план, для Make сверяем аргументы команд компиляции. Команды из сохранённых журналов не исполняются. Повтор в замер времени не входит. Таблица сохраняет исходное число совпадений.

На Ryzen повторены 109 объектов Protobuf, 295 OpenCV, 20 FFmpeg и два объекта OpenSSL. Все 426 совпали при повторе. Внутри объектов у 109, 295, 11 и 0 соответственно обнаружился путь к временному каталогу. Для OpenSSL сначала создаётся `crypto/buildinf.h` с именем исходного драйвера. Для OpenCV нужны восемь сгенерированных заголовков с ядрами OpenCL даже в этой конфигурации. Результат проверки показывает, что системный GCC воспроизводит байты при выравнивании условий. Он не устанавливает индивидуальную причину каждого расхождения и не распространяется на другие архитектуры.
