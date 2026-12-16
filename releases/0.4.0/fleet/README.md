# GCC, igcc and Clang on five projects

**9 of 45 clean builds verified.** Each row covers three fresh builds and three successful smoke tests. [Projects, flags and reproduction](../../../bench/fleet/) · [Machine-readable summary](summary.json) · [Pinned GitHub sources](../../../bench/fleet/sources.json)

| Project | Machine | GCC objects | GCC, s | igcc, s | Clang, s | igcc time vs GCC | Identical .o |
|---|---|---:|---:|---:|---:|---:|---:|
| [oneTBB](x86/onetbb.json.xz) | Core i3 M 380 | 40 | 30.95 | **27.40** | 41.09 | -11.5% | 40 |
| [Protobuf](x86/protobuf.json.xz) | Core i3 M 380 | 200 | 143.69 | **123.34** | 215.74 | -14.2% | 91 |
| [OpenSSL](x86/openssl.json.xz) | Core i3 M 380 | 2180 | 259.27 | **244.78** | 338.04 | -5.6% | 2178 |

Each value is one wall-clock measurement. Negative percentages mean less waiting with igcc. GCC 14.2, igcc 0.4.0 and Clang 19.1.7 ran sequentially on Debian 13. Ryzen uses ten jobs and the other machines four. The order rotates. Setup and smoke tests are outside the timed section. PCH, unity and object cache are disabled.

The last column counts byte-identical GCC and igcc objects. Absolute paths, embedded compiler names and generated inputs can change the bytes. A smoke test covers selected behavior only. A dagger marks a different Clang object set, where no winner is highlighted. Click a project name to download the compressed JSON with logs, checksums, execution order and peak process memory.

---

# GCC, igcc и Clang на пяти проектах

**Проверено 9 из 45 чистых сборок.** В строке три сборки с нуля и три успешные проверки запуска. [Проекты, флаги и команды](../../../bench/fleet/) · [Сводка в JSON](summary.json) · [Ревизии исходников](../../../bench/fleet/sources.json)

| Проект | Стенд | Объектов GCC | GCC, с | igcc, с | Clang, с | Время igcc к GCC | Идентичных .o |
|---|---|---:|---:|---:|---:|---:|---:|
| [oneTBB](x86/onetbb.json.xz) | Core i3 M 380 | 40 | 30,95 | **27,40** | 41,09 | -11,5% | 40 |
| [Protobuf](x86/protobuf.json.xz) | Core i3 M 380 | 200 | 143,69 | **123,34** | 215,74 | -14,2% | 91 |
| [OpenSSL](x86/openssl.json.xz) | Core i3 M 380 | 2180 | 259,27 | **244,78** | 338,04 | -5,6% | 2178 |

Каждое время получено за один запуск. Минус в столбце сравнения означает экономию времени при переходе с GCC на igcc. GCC 14.2, igcc 0.4.0 и Clang 19.1.7 работали по очереди на Debian 13. На Ryzen использовалось десять заданий, на остальных машинах по четыре. Порядок менялся. Настройка и проверка запуска измерены отдельно. PCH, unity и кэш объектов отключены.

Последняя колонка показывает число побайтно одинаковых объектов GCC и igcc. На байты могут влиять пути, названия компиляторов и генерируемые входы. Короткая проверка запуска охватывает отдельные сценарии. Знак † отмечает другой набор объектов Clang, в такой строке лучшее время не выделяем. По названию проекта можно скачать сжатый JSON с журналами, хешами, порядком запусков и пиковым расходом памяти одного процесса.
