# Rebuild a Qt target without telling the cache what will change

[По-русски](#проверка-кеша-без-подсказки-о-будущей-правке) · [Five measured edits](RESULTS.md) · [Пять правок с замерами](RESULTS.md#по-русски)

**One pre-edit index can answer different header edits.** The cache learns which macro changed by comparing the old and current header. It does not receive a list of affected files, the expected number of hits or the new object hashes. An unsupported edit delegates the actual Ninja command to ordinary GCC. A live launcher failure stops the build.

This is a local research harness for the [frozen Qt Creator library](../featureninja/), separate from installed igcc. Its CMake graph has 46 Unix sources, one pre-generated moc file, one static library and a linked consumer. The graph is fixed. The cache policy and report validator have no fixed translation unit count. Read the [blind-test proposal](../featureninja/HOLDOUT.md) before choosing new cases.

## Run

Use the same trusted Debian amd64 fixture as the [Ninja trial](../featureninja/#run), with a Ninja version supporting `--quiet`. The runner needs two GNU 16.2 drivers, the matching lab6 client, the existing moc output and Qt 6.8.2 headers. Keep all inputs, paths, tools and mounts stable. Use a fresh, short private directory outside the input trees for every run.

```sh
lab=next/experiments/regions/featureholdout
python3 -B -Werror -m unittest discover -s "$lab" -v
python3 -B -Werror "$lab/run_holdout.py" \
  /usr/lib/igcc/toolchains/16/bin/g++ /work/feature1/cxx \
  /work/regions-qt /work/fh1 \
  --private /work/qthdr1/root --autogen /work/feature-auto1 \
  --launcher /work/dist/lab6-1/unpacked/usr/bin/igcc-lab-launch \
  --frozen --jobs 12 --touch
python3 -B -Werror "$lab/verify_holdout.py" /work/fh1/holdout.json
```

Choose one mode. Use `--reverse` to measure the cache first. Reduce `--jobs` to fit available CPUs and memory.

| Option | What the runner does |
| --- | --- |
| `--touch` | Rewrite the same bytes to change the header timestamp. This differs from the subsequent no-op. |
| `--feature QT_FEATURE_permissions` | Flip one existing feature between 1 and −1. This particular example is a calibration case. |
| `--replacement /private/new-header.h` | Read a trusted complete replacement. Other edits, including comments or multiple simultaneous switches, require ordinary compilation. |

Only the private copy of `QtCore/qtcore-config.h` changes. The importable functions `definitions`, `flip` and `classify` operate on bytes. A local syntax check on Qt 6.8.2 exercised both directions for 42 QtCore, 56 QtGui and 4 QtTest feature definitions. That tests the edit parser alone. The full graph currently selects only the QtCore header. A complex header such as `qconfig.h` is outside this grammar.

## What gets measured

1. Record the original graph with tracing. Keep complete macro histories, include searches, products and depfiles in a private content-addressed store. No edited header or edited output is used to choose these records.
2. Rebuild the same bytes with uninstrumented GCC and compare every output before sealing the index. The probe object was built against the original configuration.
3. Apply the edit for the first side. Revert the change, let ordinary GCC rebuild and check the original state again. Apply the same edit for the second side. Both sides use the same output paths and a genuine Ninja invocation. Each of the five builds requires a following no-op.
4. Compare both edited builds by bytes and verify the dependency graph, archive member order, executable and consumer behavior. The result may legitimately match the original or differ. The reference determines the answer.

The score uses only the two edited builds. The cached timer includes identity checks, preflight, disk lookup, launcher startup, restoration, ordinary compilation on misses, archive and link. It ends at Ninja exit. The uninstrumented GCC timer starts with configured commands. CMake setup, initial recording, independent controls, the rewind, output verification and no-op checks are separate. Misses run ordinary GCC **without recording a future generation**. The previous [Ninja fixture](../featureninja/) also charged for recording misses, so the ratios measure different work.

`verify_holdout.py` accepts multiple reports from the same measurement code and baseline fixture. It checks version fingerprints, stage order, arithmetic, control outputs, graph checks, hits and fallbacks before reporting per-pair summaries. The output digest binds paths inside each disposable workspace. Compare outputs within a pair. Across different work directories use the fixture fingerprint and aggregate times. Keep the host's CMake, Ninja, ar and mold unchanged as well.

## When reuse is refused

* The launcher maps a digest of the working directory, watched environment and exact arguments to a unique CMake output. The disk key also binds both compiler invocations, driver and frontend identities, assembler, private trace destinations and selected header path.
* For a changed header, the policy accepts only an otherwise byte-identical sign flip in a simple configuration file. It requires one visit, one definition at the right physical file and no other event for that macro. It rechecks all recorded positive and negative searches. Repeated definitions, observed reads, changed inputs, unknown options, unavailable evidence or an invalid product send the untouched command to GCC.
* A refused lookup is different from a failed launch. The client may execute the original command only on an explicit refusal before any output is touched. An unknown or duplicate request, interrupted connection, compiler error, diagnostic, timeout, missing or stale depfile, or output mismatch invalidates the run. A failed run receives no successful report. The command line prints bounded failure categories and code locations, without compiler text or paths.

# Проверка кеша без подсказки о будущей правке

**Одна запись исходной сборки подходит для проверки разных изменений заголовка.** Кеш сам сравнивает байты и определяет, какой флаг поменялся. Он не получает ожидаемое число попаданий, перечень затронутых файлов и результаты контрольной сборки после правки. При неподдерживаемом изменении исходную команду Ninja исполняет обычный GCC.

Это отдельный опыт на [фиксированном графе Qt Creator](../featureninja/). В нём 46 исходников под Unix и один заранее созданный файл moc. Политика кеша и проверка отчёта не требуют конкретного числа файлов. Для новых серий есть [проект методики закрытой проверки](../featureninja/HOLDOUT.md).

## Запуск и режимы

[Команды выше](#run) рассчитаны на тот же доверенный стенд Debian amd64, два драйвера GNU 16.2 и клиент lab6. Для каждого опыта нужна новая короткая рабочая папка. Пока идёт сборка, исходники, заголовки, сгенерированные файлы и инструменты должны оставаться неизменными. Меняется только частная копия `QtCore/qtcore-config.h`.

* `--touch` обновляет время заголовка, оставляя байты прежними. Это отдельный сценарий. Ещё одна сборка сразу после него должна быть холостой.
* `--feature QT_FEATURE_permissions` меняет 1 на −1 или наоборот у существующего макроса. Уже изученные флаги используем для калибровки.
* `--replacement /private/new-header.h` принимает полную доверенную версию заголовка. Комментарии, несколько одновременных правок и другие неподдержанные изменения отправляют команды в GCC.
* `--reverse` ставит кеш первым в паре. Через `--jobs` можно снизить число задач, если ограничены ядра или память.

На локальных заголовках Qt 6.8.2 проверили разбор в обоих направлениях для 42 флагов QtCore, 56 флагов QtGui и 4 флагов QtTest. Это проверка разбора правки. Через полный граф сейчас меняется только заголовок QtCore.

## Что проверяем

Сначала записываем исходную сборку, затем собираем те же байты обычным GCC. Только после сравнения открываем индекс для чтения. Первую сторону пары измеряем после правки. Возвращаем исходное состояние, пересобираем через GCC и проверяем его ещё раз. Повторяем ту же правку для второй стороны. Сразу после каждой из пяти сборок требуется холостой вызов Ninja.

Сверяем байты объектов и зависимостей, граф, порядок членов архива, библиотеку, исполняемый файл и поведение программы. После правки результаты вправе измениться или остаться прежними. Это определяет контрольная сборка.

Во время кеша входят проверка инструментов и входов, поиск, запуск обработчика команд, восстановление, обычная компиляция промахов, упаковка и линковка. Оба таймера заканчиваются при выходе Ninja. Предварительная настройка CMake, наполнение кеша, контрольные проходы, сверка и холостые вызовы учитываются отдельно. **Промахи сейчас не записывают следующее поколение кеша.** В [предыдущем опыте](../featureninja/) их запись входила в замер. Напрямую сравнивать такие коэффициенты нельзя.

В `verify_holdout.py` можно передать несколько отчётов. Скрипт проверит общую версию измерителя и исходного стенда, порядок шагов, суммы времён, совпадение контрольных результатов, число попаданий и отказов. Сами продукты сравниваем внутри пары, поскольку абсолютные пути в разных рабочих каталогах отличаются.

## Когда кеш отказывается

Подпись клиента связывает команду с каталогом, окружением и конкретным выходом CMake. Ключ дисковой записи дополнительно учитывает оба драйвера, оба frontend-процесса, ассемблер, пути журналов и выбранный заголовок. Для изменённого файла допускается только одна смена знака при неизменности всех остальных байтов. Нужны один визит в заголовок, одно определение флага в нужном файле и отсутствие других событий для этого флага. Повторно проверяются успешные и неуспешные поиски зависимостей.

Если данных недостаточно или флаг читался, обычный компилятор получает исходную команду до изменения выходных файлов. Ошибка запуска, обрыв связи, неизвестный или повторный запрос, диагностика компилятора, таймаут, старый или пропущенный файл зависимостей и любое расхождение результатов прерывают опыт. Успешный отчёт при этом не создаётся. В сводку попадают только категории ошибок и места проверок в коде без путей и содержимого диагностики.
