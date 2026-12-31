# Recheck paths by the commands that observed them

[По-русски](#группы-путей-по-набору-команд)

**One helper process returned 151 digests for 4,560 input names.** All 151 matched separate runs of the [original C++ validator](../../featureindex/inputs.cc) byte for byte. A change to a covered source can now reject just its group of observers. This is a local experiment on the [Mac Qt cross-compiler trace](../replay/). It does not authorize a cache hit or affect the installed compiler.

## Why the extra control matters

The trace has 45 clean commands, 40 existing candidates and 123 distinct sets of observers. Separating the commands for which a file's timestamp matters yields 151 groups. The original validator still checks **all** regular non-selected file timestamps. Splitting roles prepares for a future experiment and preserves the original policy here.

| Prebuilt request, warm filesystem | Original | Buffered single group | Buffered 151 groups |
| --- | ---: | ---: | ---: |
| [First 10 pairs](mac.json), median ms | 196.07 | — | 185.90 |
| [Second 10 pairs](repeat.json), median ms | 112.49 | — | 102.04 |
| [12 triples](transport.json), median ms | 174.08 | 123.03 | 155.10 |

The pairs alternate order. The triples use all six orders twice. The buffered single group returns the same digest as the original. In the triples, the grouped helper took less time than the original in 10 of 12 cases. It beat the buffered single group in just 2. The median ratio of grouped time to buffered single-group time was **1.147**. This is a cost for finer invalidation. The buffered and original paths differ in how they read the request, framing, executable layout and output validation. This comparison cannot attribute the faster runs to one of those differences.

Times cover a fresh helper process, sending the request, filesystem validation, receiving the answer and checking it in Python. The grouped path includes mask subtraction. Request construction, compiler execution, cache restoration and linking are outside this timer. Absolute times moved substantially across runs. These helper timings give no project build speedup estimate.

## What changes

* [Python](groups.py) forms one sorted set per observation mask and timestamp role. Each request includes the selected header. A content change through aliases affects every group containing a changed observation. The caller subtracts their combined masks from a separately approved set. A replacement selected header or an unapproved configuration edit still requires a separate rejection by the caller.
* [The C++ harness](groups.cc) compiles the original source into a separate executable. Each group invokes its unchanged `inspect()` against one complete in-memory request. It rereads the selected header for each group. This avoids a second implementation of its filesystem rules. In particular, a failed search records the error class. The stronger component checks from the [path experiment](../../featurepaths/) remain separate.
* One envelope holds a version, a digest of the ordered masks, a group count and length-prefixed original requests. Integers use unsigned 32-bit big-endian encoding. A trailing SHA-256 covers the entire preceding envelope. On success, the reply holds that request digest followed by one digest per group and a digest of the preceding reply bytes. A checksum detects corruption. The original evidence, tool images, command order and group layout must still be trusted and immutable.
* Reject a different selected header within the request, repeated non-selected names, bad lengths, bad digests, extra bytes, malformed packets and any original inspector failure. Return no partial digests. Limits are 16 MiB per request, 32,768 groups and 262,144 non-selected names. For this fixture the request grew from 530,702 to 562,894 bytes. The response grew from 65 to 4,896 bytes.

## Reproduce

Tests compile both helpers into a temporary directory using C++17 and OpenSSL libcrypto. On Debian the development package is `libssl-dev`. Check its installation with `dpkg-query -W libssl-dev`. They compare individual command and group decisions after on-disk changes and include malformed packets around 64 KiB and 128 KiB. The two studies additionally require the original private `dates1` tree, unchanged and externally frozen. They do not edit the input tree.

```sh
python3 -B -Werror -m unittest discover -v
python3 -B -Werror study_groups.py "${DATES1:?set DATES1 to the original trace directory}" --pairs 10
python3 -B -Werror transport.py "$DATES1"
```

# Группы путей по набору команд

Один процесс проверил 4 560 имён и выдал **151 отпечаток**. Каждый совпал с результатом отдельного запуска исходного проверяющего кода. В архиве 45 успешно собранных команд и 40 возможных попаданий после правки заголовка. Для 123 разных наборов команд дополнительно разделили файлы по роли времени изменения. В этой версии сохраняется строгая проверка времени исходного валидатора.

При изменении файла снимаем разрешение со всех команд, которые его наблюдали. По остальным решение по-прежнему зависит от независимой проверки исходников и самой правки. В том же процессе повторно проверяем выбранный заголовок для каждой группы. Если пакет обрезан, содержит повторы или проверка любой группы завершилась ошибкой, частичных результатов нет. Контрольная сумма обнаруживает порчу. Сохранённый порядок команд и соответствие путей группам должны оставаться доверенными.

По [таблице выше](#why-the-extra-control-matters) особенно важна третья серия. В ней сравнили исходную программу, обработку одного заранее считанного пакета и обработку 151 группы. Проверили все шесть порядков по два раза. Групповой вариант обошёл исходный в 10 случаях из 12, но один заранее считанный пакет оказался быстрее группового в 10 случаях из 12. Медиана попарного отношения времени для групп к одному пакету составила 1,147. Получается около 15% дополнительных затрат за возможность сохранить часть попаданий при изменениях.

Здесь измеряли запуск и работу проверяющей программы с готовым запросом, включая чтение файлов и разбор результата. Абсолютное время заметно менялось между сериями. Время компиляции и линковки в эти числа не входит. На Debian нужны компилятор C++17 и заголовки OpenSSL из `libssl-dev`. [Команды запуска приведены выше](#reproduce).
