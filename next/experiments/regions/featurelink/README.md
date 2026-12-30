# From an edit to a runnable Qt program

**The disk cache restored 41 objects, rebuilt six and cut the time to a linked program from about 54 s to 11 s** on one Qt Creator library. Both builds used the same archive and link commands. [По-русски](#по-русски)

![Serial rebuild wall times on Ryzen](time-en.svg)

This is an experiment. The published igcc and lab6 packages do not enable this cache. It requires the input tree to stay unchanged while the group is being compiled. We used a private copy of Qt 6.8.2 and the 47 Unix C++ units of Qt Creator 16.0.1 QmlPuppetCommunication, including generated moc code. Each compiler command ran separately, one at a time, on a Ryzen 5 3600 with Debian. The ordinary compiler is GNU 16.2. Both builds use C++20 Debug, GNU ar and mold. No PCH or unity build.

### Wall time in seconds

| Edit | Order | GNU 16.2 | Cache | Speedup |
|---|---|---:|---:|---:|
| Header | GNU first | 53.630 | 10.685 | 5.019× |
| Header | Cache first | 53.609 | 10.658 | 5.030× |
| Header + C++ | Cache first | 53.737 | 10.699 | 5.023× |
| Header + C++ | GNU first | 53.731 | 10.672 | 5.035× |

Bars show the mean of the two times for each side. The speedup on the chart divides those means. The [local protocol](METHOD.md) describes both commands, what is timed and how to verify the full reports. [Per-stage durations](wall-ns.json) use nanoseconds. The full reports stay on the host.

* **Header only.** Switching `QT_FEATURE_datestring` affected two objects. Only debug sections and relocations changed. See [the input and object audit](../featuredates/).
* **Header and C++ together.** The same switch plus an edit to `InputEventCommand` changed the result observed by an unchanged consumer from 1 to 7. The edited file was already one of the six that required compilation. All 47 dependency files matched the header-only controls. Every pair checked the objects, dependencies, archive member order, archive bytes, binary and program output.
* **Cost of saving state.** The cache was already populated by a separate process. The [first recording](../featuredates/) took about 54.74 s to compile and 2.08 s to store the entries in the initial run. The [batch check](../featurebatch/) avoids reading thousands of shared headers once per command.

This measures two related edits on one library. A single source-only change ordinarily invalidates far fewer files. A fresh build, a parallel Ninja build and a full application have different costs.

## По-русски

**Дисковый кеш вернул 41 объект, компилятор пересобрал шесть. На одной библиотеке Qt Creator время до готовой программы сократилось примерно с 54 до 11 секунд.** Команды создания библиотеки и линковки у обеих сторон одинаковые.

![Время до готовой программы на Ryzen](time-ru.svg)

Это исследовательский режим. В выпущенных пакетах igcc и lab6 такого кеша пока нет. На время обработки группы исходники и заголовки должны оставаться неизменными. Взяли отдельную копию Qt 6.8.2 и все 47 единиц трансляции Unix-библиотеки QmlPuppetCommunication из Qt Creator 16.0.1, включая код moc. На Ryzen 5 3600 под Debian запускали по одной команде компиляции за раз. Базовый компилятор GNU 16.2. Обе стороны использовали C++20 Debug, GNU ar и mold. Без PCH и unity.

### Время в секундах

| Правка | Порядок | GNU 16.2 | Кеш | Ускорение |
|---|---|---:|---:|---:|
| Заголовок | Сначала GNU | 53,630 | 10,685 | 5,019× |
| Заголовок | Сначала кеш | 53,609 | 10,658 | 5,030× |
| Заголовок + C++ | Сначала кеш | 53,737 | 10,699 | 5,023× |
| Заголовок + C++ | Сначала GNU | 53,731 | 10,672 | 5,035× |

Полоски показывают среднее время двух запусков каждой стороны. Множитель на графике получен делением этих средних. В [методике](METHOD.md) есть команды запуска, границы замера и проверка полных отчётов. [Длительности отдельных этапов](wall-ns.json) указаны в наносекундах. Полные отчёты остались на стенде.

* **Только заголовок.** Переключение `QT_FEATURE_datestring` изменило два объектных файла. Различия затронули только отладочные секции и релокации. Подробнее в [проверке объектов](../featuredates/).
* **Заголовок и код C++ вместе.** При том же переключении изменили поведение `InputEventCommand`. Одна и та же проверочная программа получила 7 вместо 1. Изменённый файл и так входил в шесть требующих компиляции. Все 47 списков зависимостей совпали с предыдущей проверкой. Для каждой пары сверили объекты, зависимости, порядок членов архива, байты библиотеки, исполняемый файл и ответ программы.
* **Цена сохранения состояния.** Кеш заранее заполнил отдельный процесс. При [первой записи](../featuredates/) компиляция заняла около 54,74 с и сохранение данных ещё 2,08 с. [Общая проверка](../featurebatch/) позволяет избежать повторного чтения одних и тех же заголовков.

Обе правки относятся к одной библиотеке. Когда меняется только один исходный файл, обычная сборка часто и так затрагивает очень мало файлов. Для чистой сборки, параллельного запуска Ninja и целого приложения нужны отдельные замеры.
