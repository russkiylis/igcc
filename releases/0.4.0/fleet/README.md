# GCC, igcc and Clang on five projects

**45 of 45 clean builds verified.** Each row covers three fresh builds and three successful smoke tests. [Projects, flags and reproduction](../../../bench/fleet/) · [Machine-readable summary](summary.json) · [Pinned GitHub sources](../../../bench/fleet/sources.json)

**Charts**  [Ryzen 5 3600](pc.svg) · [Core i3 M 380](x86.svg) · [ARM64 VM](arm.svg)

![Total time for five fresh builds on each machine](totals.svg)

Each bar sums five build times before rounding. Longer builds have more weight. Compare bars within a machine.

| Project | Machine | GCC objects | GCC, s | igcc, s | Clang, s | igcc time vs GCC | Identical .o |
|---|---|---:|---:|---:|---:|---:|---:|
| [oneTBB](pc/onetbb.json.xz) | Ryzen 5 3600 | 40 | 4.10 | **3.59** | 5.32 | -12.3% | 40 |
| [oneTBB](x86/onetbb.json.xz) | Core i3 M 380 | 40 | 30.95 | **27.40** | 41.09 | -11.5% | 40 |
| [oneTBB](arm/onetbb.json.xz) | ARM64 VM | 40 | 6.38 | **6.37** | 7.06 | -0.2% | 40 |
| [Protobuf](pc/protobuf.json.xz) | Ryzen 5 3600 | 200 | 18.26 | **15.58** | 26.64 | -14.7% | 91 |
| [Protobuf](x86/protobuf.json.xz) | Core i3 M 380 | 200 | 143.69 | **123.34** | 215.74 | -14.2% | 91 |
| [Protobuf](arm/protobuf.json.xz) | ARM64 VM | 200 | 47.05 | **39.63** | 59.24 | -15.8% | 91 |
| [OpenSSL](pc/openssl.json.xz) | Ryzen 5 3600 | 2180 | 35.53 | **33.39** | 42.87 | -6.0% | 2178 |
| [OpenSSL](x86/openssl.json.xz) | Core i3 M 380 | 2180 | 259.27 | **244.78** | 338.04 | -5.6% | 2178 |
| [OpenSSL](arm/openssl.json.xz) | ARM64 VM | 2164 | 114.08 | 93.74 | **78.26** | -17.8% | 2162 |
| [FFmpeg](pc/ffmpeg.json.xz) | Ryzen 5 3600 | 2026 | 33.86 | **32.04** | 43.11 | -5.4% | 2006 |
| [FFmpeg](x86/ffmpeg.json.xz) | Core i3 M 380 | 2026 | 252.54 | **240.36** | 327.73 | -4.8% | 2006 |
| [FFmpeg](arm/ffmpeg.json.xz) | ARM64 VM | 1996 | 144.44 | 140.85 | **119.52** | -2.5% | 1976 |
| [OpenCV](pc/opencv.json.xz) | Ryzen 5 3600 | 386 | 45.37 | **37.92** | 62.48 | -16.4% | 91 |
| [OpenCV](x86/opencv.json.xz) | Core i3 M 380 | 386 | 358.32 | **299.46** | 505.13 | -16.4% | 91 |
| [OpenCV](arm/opencv.json.xz) | ARM64 VM | 388 | 140.10 | **116.05** | 126.45 | -17.2% | 93 |

Each value is one wall-clock measurement. Negative percentages mean less waiting with igcc. GCC 14.2, igcc 0.4.0 and Clang 19.1.7 ran sequentially on Debian 13. Ryzen uses ten jobs and the other machines four. The order rotates. Setup and smoke tests are outside the timed section. PCH, unity and object cache are disabled.

The last column counts byte-identical GCC and igcc objects. Absolute paths, embedded compiler names and generated inputs can change the bytes. A smoke test covers selected behavior only. A dagger marks a different Clang object set, where no winner is highlighted. Click a project name to download the compressed JSON with logs, checksums, execution order and peak process memory.

**Same-tree check on Ryzen.** 4,406 of 4,832 objects matched immediately. System GCC reproduced all 426 remaining objects using the original igcc paths and generated inputs. This check is outside the timers. [Protobuf](pc/protobuf-paths.json) · [OpenSSL](pc/openssl-paths.json) · [FFmpeg](pc/ffmpeg-paths.json) · [OpenCV](pc/opencv-paths.json). On the [Core i3](x86/protobuf-paths.json) we repeated the check for Protobuf only, matching the other 109 of 200 files.

---

# GCC, igcc и Clang на пяти проектах

**Проверено 45 из 45 чистых сборок.** В строке три сборки с нуля и три успешные проверки запуска. [Проекты, флаги и команды](../../../bench/fleet/) · [Сводка в JSON](summary.json) · [Ревизии исходников](../../../bench/fleet/sources.json)

**Графики**  [Ryzen 5 3600](pc.svg) · [Core i3 M 380](x86.svg) · [ARM64 VM](arm.svg)

![Время пяти чистых сборок на каждом стенде](totals-ru.svg)

В каждой группе сложили пять времён по исходным журналам до округления. Дольше идущие сборки сильнее влияют на итог. Сравнивай полоски внутри одной машины.

| Проект | Стенд | Объектов GCC | GCC, с | igcc, с | Clang, с | Время igcc к GCC | Идентичных .o |
|---|---|---:|---:|---:|---:|---:|---:|
| [oneTBB](pc/onetbb.json.xz) | Ryzen 5 3600 | 40 | 4,10 | **3,59** | 5,32 | -12,3% | 40 |
| [oneTBB](x86/onetbb.json.xz) | Core i3 M 380 | 40 | 30,95 | **27,40** | 41,09 | -11,5% | 40 |
| [oneTBB](arm/onetbb.json.xz) | ARM64 VM | 40 | 6,38 | **6,37** | 7,06 | -0,2% | 40 |
| [Protobuf](pc/protobuf.json.xz) | Ryzen 5 3600 | 200 | 18,26 | **15,58** | 26,64 | -14,7% | 91 |
| [Protobuf](x86/protobuf.json.xz) | Core i3 M 380 | 200 | 143,69 | **123,34** | 215,74 | -14,2% | 91 |
| [Protobuf](arm/protobuf.json.xz) | ARM64 VM | 200 | 47,05 | **39,63** | 59,24 | -15,8% | 91 |
| [OpenSSL](pc/openssl.json.xz) | Ryzen 5 3600 | 2180 | 35,53 | **33,39** | 42,87 | -6,0% | 2178 |
| [OpenSSL](x86/openssl.json.xz) | Core i3 M 380 | 2180 | 259,27 | **244,78** | 338,04 | -5,6% | 2178 |
| [OpenSSL](arm/openssl.json.xz) | ARM64 VM | 2164 | 114,08 | 93,74 | **78,26** | -17,8% | 2162 |
| [FFmpeg](pc/ffmpeg.json.xz) | Ryzen 5 3600 | 2026 | 33,86 | **32,04** | 43,11 | -5,4% | 2006 |
| [FFmpeg](x86/ffmpeg.json.xz) | Core i3 M 380 | 2026 | 252,54 | **240,36** | 327,73 | -4,8% | 2006 |
| [FFmpeg](arm/ffmpeg.json.xz) | ARM64 VM | 1996 | 144,44 | 140,85 | **119,52** | -2,5% | 1976 |
| [OpenCV](pc/opencv.json.xz) | Ryzen 5 3600 | 386 | 45,37 | **37,92** | 62,48 | -16,4% | 91 |
| [OpenCV](x86/opencv.json.xz) | Core i3 M 380 | 386 | 358,32 | **299,46** | 505,13 | -16,4% | 91 |
| [OpenCV](arm/opencv.json.xz) | ARM64 VM | 388 | 140,10 | **116,05** | 126,45 | -17,2% | 93 |

Каждое время получено за один запуск. Минус в столбце сравнения означает экономию времени при переходе с GCC на igcc. GCC 14.2, igcc 0.4.0 и Clang 19.1.7 работали по очереди на Debian 13. На Ryzen использовалось десять заданий, на остальных машинах по четыре. Порядок менялся. Настройка и проверка запуска измерены отдельно. PCH, unity и кэш объектов отключены.

Последняя колонка показывает число побайтно одинаковых объектов GCC и igcc. На байты могут влиять пути, названия компиляторов и генерируемые входы. Короткая проверка запуска охватывает отдельные сценарии. Знак † отмечает другой набор объектов Clang, в такой строке лучшее время не выделяем. По названию проекта можно скачать сжатый JSON с журналами, хешами, порядком запусков и пиковым расходом памяти одного процесса.

**Повтор на Ryzen.** Сразу совпали 4406 из 4 832 объектов. Системный GCC воспроизвёл все оставшиеся 426 при одинаковых путях и сгенерированных входах. Время повторной проверки в таблицу не входит. [Protobuf](pc/protobuf-paths.json) · [OpenSSL](pc/openssl-paths.json) · [FFmpeg](pc/ffmpeg-paths.json) · [OpenCV](pc/opencv-paths.json). На [Core i3](x86/protobuf-paths.json) так проверили только Protobuf, совпали ещё 109 из 200 файлов.
