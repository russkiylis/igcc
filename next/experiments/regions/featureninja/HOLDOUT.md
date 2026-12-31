# A blind test for shared-header edits

**Proposed protocol, no scores yet.** The current [Ninja fixture](README.md) knows one exact header change, the expected number of cache hits and the two objects that must change. That makes it a regression test. Use a separate runner for the procedure below.

## Before any timed run

1. Screen optimizations on the public development edits first. Keep `QT_FEATURE_datestring` and `QT_FEATURE_permissions` out of the score. Freeze the candidate, GCC reference, flags, job limits, linker, machine and scoring rules before choosing the held-out changes.
2. Let the project owner prepare independent edits locally, preferably sampled from actual commits. Build the unmodified project with ordinary GCC and use `ninja -t deps` to count how many objects depend on each shared header. Choose across low, medium and high fan-out using the project's own distribution. Keep the same selection throughout the comparison. Do not look at the candidate's traces, expected hits or timing to choose cases.
3. Keep each edit and its local identifier private. The owner controls the build machine, with network access disabled during compilation. The compiler needs access to the working tree. The person evaluating the aggregate results needs only counts and times. Keep the reference outputs and future edits outside the candidate's workspace.

| Kind of edit | What it tests |
| --- | --- |
| Change an unused configuration value or an unused declaration | Reuse when many file timestamps become stale |
| Change a value that affects a conditional include | The set and contents of dependencies can both change |
| Change an inline function, template body or default argument | Real code can change without a new symbol name |
| Change layout or a Qt meta-object declaration | Rebuild affected objects and regenerate moc when required |
| Edit a shared header and one implementation together | A header hit must not hide an independently modified source |
| Introduce a deliberate compile error, then fix it | Never hide diagnostics or reuse a failed build as valid |

Keep an isolated source-only edit and a no-op as controls. Record the first build independently. Include actual generated headers when the project uses them. Until stable inputs can be guaranteed, use the normal compiler for those edges and charge that time to the candidate.

## Run and score

* Start every side from the same pre-edit revision and a successful build. Preserve only pre-edit state. Recreate equivalent paths, timestamps, configuration and tools. Do not reuse the other side's post-edit products. Apply the same private edit, then let the real build system schedule the work. Disclose any library-only timing separately.
* Time from launching the user's build command until it exits, including cache startup, lookup, fallback, generation, archive creation and linking. Alternate order in balanced pairs. For example, use four pairs with each side first twice. Observe first, verify after stopping the timer. A repeated no-op must do no work.
* An independent GCC build of the edited revision is the reference. Compare output sets, object and depfile bytes, the valid dependency graph, archive order, archive and program bytes, diagnostics and smoke tests. Changes to the graph or the number of objects can be correct. Never require an assumed hit count. If two plain GCC builds disagree, classify the case as non-reproducible and disclose it. Never count it as a pass.
* Report a mismatch as a failed correctness gate. A missed optimization, fallback or slowdown stays in the timing distribution. Deliberate failures must fail with the expected diagnostics and recover correctly after the fix. Report them separately from successful build times.
* For each successful edit compute the median of paired GCC / candidate times. Publish counts by edit class and fan-out, the median across edits, the fraction slower and the worst slowdown. Keep first builds separate. Once an edit informs an optimization, move it to the development set and use fresh edits for the next blind test.

# Закрытая проверка правок общих заголовков

**Это предложение для следующего опыта. Результатов пока нет.** В [текущем графе Ninja](README.md) заранее известны конкретная правка, число попаданий и два изменившихся объекта. Такой тест помогает отлавливать регрессии. Для закрытого зачёта нужен отдельный измеритель.

## Что зафиксировать заранее

1. Быстрый отсев идей проводим на открытых примерах. Уже изученные `QT_FEATURE_datestring` и `QT_FEATURE_permissions` оставляем для разработки. До выбора контрольных правок фиксируем сборки компиляторов, флаги, число задач, линкер, стенд и правила подсчёта.
2. Владелец проекта локально готовит независимые правки, по возможности из настоящих коммитов. По `ninja -t deps` обычной сборки GCC считаем, сколько объектов зависят от каждого заголовка. Берём заголовки с малым, средним и большим числом зависимых объектов относительно этого проекта. Не используем прогноз кеша или времена кандидата для отбора.
3. Правки и их идентификаторы остаются у владельца. При сборке на изолированной машине отключаем сеть. Компилятору нужен доступ к дереву проекта. Для разбора результата достаточно сводных чисел без содержимого файлов, имён, аргументов компиляции и диагностик. Контрольные результаты и следующие правки держим вне рабочего каталога кандидата.

Нужны правки разного характера. Меняем неиспользуемую настройку, значение в условном подключении заголовка, тело шаблона или inline-функции, расположение полей типа или объявление для moc. Отдельно проверяем одновременную правку заголовка и исходника. Намеренная ошибка и её последующее исправление проверяют, что кеш не скрывает диагностику. Правка одного исходника и повторный запуск без изменений нужны как контроль. Если генераторы могут менять файлы во время общей проверки, соответствующие команды пока выполняет обычный GCC. Это время включаем в результат кандидата.

## Как сравнивать

* Перед каждой стороной возвращаем исходную версию и состояние успешной сборки до правки. Выравниваем пути, временные метки, конфигурацию и инструменты. Готовые результаты после правки между сторонами не переносим. Планированием управляет настоящая система сборки.
* Считаем время от запуска обычной команды сборки до её выхода. Учитываем запуск кеша, поиск, переходы на GCC, генераторы, архив и линковку. Порядок чередуем, например в четырёх парах каждая сторона дважды идёт первой. Сначала снимаем время, затем сверяем результаты. Сразу после сборки повторный запуск должен быть холостым.
* Истина определяется независимой сборкой GCC уже после правки. Сверяем набор выходов, байты объектов и зависимостей, граф, порядок членов архива, сам архив и программу, диагностику и короткие тесты. Число объектов и граф могут законно измениться. Ожидаемое число попаданий не задаём. Если два обычных запуска GCC расходятся, отдельно отмечаем невоспроизводимый пример и исключаем его из числа успешных проверок.
* Несовпадение проваливает проверку корректности. Промахи кеша, переходы на GCC и замедления остаются в статистике. Намеренные ошибки должны давать ожидаемую диагностику и допускать правильную пересборку после исправления. Их учитываем отдельно.
* По каждой успешной правке считаем медиану отношений времени GCC ко времени кандидата внутри пар. Публикуем число опытов по видам правок и охвату, медиану по правкам, долю замедлений и худшее замедление. Чистую сборку показываем отдельно. Если конкретная правка подсказала оптимизацию, переводим её в открытый набор для разработки.
