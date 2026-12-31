# When GCC chooses a different name for the same file

**Two builds read the same bytes from the same inode, yet produced different object and dependency files.** The earlier input check accepted the old observation. The path check detected the change. [По-русски](#когда-один-и-тот-же-файл-попадает-в-сборку-под-разными-именами)

## Reproduce with synthetic files

1. Create `left.h` containing a string initialized from `__FILE__`. Give it a second hard link, `next.h`.
2. In a system include directory create a long symbolic name referring to `../left.h`. Include it with angle brackets and compile with the instrumented GNU 16 frontend.
3. Between the two frozen passes, redirect just that link to `../next.h`. Both hard links remain accessible. Their contents, inode and modification time stay the same.
4. Replay the original search and dependency evidence, then compile again. With this fixture GCC uses the shorter resolved spelling. The first dependency list and program string refer to `left.h`. The second pair refers to `next.h`.

| Observed output | Earlier shared inspection | Component check | Fresh GCC result |
| --- | --- | --- | --- |
| Debian amd64, object | Accepted old evidence | Rejected reuse | Different .o and .d |
| macOS host, Linux cross frontend | Accepted old evidence | Rejected reuse | Different .s and .d |

This is a counterexample to extending the earlier check to arbitrary link changes. The controlled Qt benchmark keeps its links fixed. There is no evidence here of a mismatch on those runs.

Run from the checkout root. A fresh temporary directory is created inside the supplied scratch parent and removed on exit. The compiler must have the experiment's include tracing enabled.

```sh
lab=next/experiments/regions/featurepaths
python3 -B -Werror -m unittest discover -s "$lab" -v
python3 -B -Werror "$lab/probe_names.py" --driver /work/feature1/cxx --scratch /work
```

Use `--frontend /path/to/instrumented/cc1plus` instead of `--driver` for the cross test.

## What each check proves

The independent [component walk](paths.py) keeps the exact byte spelling, query role, traversed directory and file identities, raw symbolic link targets, resolved name and first failing prefix with its error. It resolves a link before interpreting the following `..`. Unsupported objects, loops and permission failures cause refusal. The tree must remain frozen throughout each pass. No process can prove an absence of intervening edits from two snapshots alone.

The [optional comparison](compare_index.py) uses a locally built [group checker](../featureindex/inputs.cc). These are six synthetic observations on macOS. A changed signature requires a fresh decision.

| Input transition | Group signature changes | Component walk changes |
| --- | --- | --- |
| Link points at another hard-link name | Yes | Yes |
| Same destination via a different link chain | No | Yes |
| Broken link points at a different missing name | No | Yes |
| Previously missing input appears | Yes | Yes |
| File contents change at the same inode | Yes | No |
| Only the separately checked feature value flips | No | No |

The group checker caught the real canonical-name counterexample. The two route-only changes above show a difference in coverage. They did not demonstrate a compiler output change. The component walk intentionally does not inspect contents. It complements byte checks and macro evidence, and cannot replace them.

```sh
python3 -B -Werror "$lab/compare_index.py" --checker /path/to/inputs --scratch /work
```

# Когда один и тот же файл попадает в сборку под разными именами

**На Debian amd64 GCC получил одинаковые байты с одного inode, но выдал разные .o и .d.** На macOS повторили опыт с кросс-компилятором для Linux. Изменились ассемблерный текст и файл зависимостей. Прежняя проверка приняла старые данные, проверка пути потребовала пересборку.

В заголовке `left.h` строка получает значение `__FILE__`. Создаём второе жёсткое имя `next.h` того же файла. В каталоге из `-isystem` помещаем длинную символическую ссылку на `../left.h`. Между проходами перенаправляем её на `../next.h`. Сами заголовки не трогаем. В этом примере GCC выбирает короткое разрешённое имя. Поэтому путь в зависимостях и строка внутри результата меняются.

Это проверка границы применимости прежнего кеша к произвольным проектам. В контролируемом опыте с Qt ссылки остаются неизменными. Из этого примера нельзя делать вывод о расхождении в тех сборках.

[Эталонный обход](paths.py) сохраняет исходные байты имени, вид запроса, пройденные каталоги, идентификаторы файлов, содержимое символических ссылок и конечное имя. Для неудачного поиска запоминает первый отсутствующий компонент и причину. Сначала раскрывает ссылку и только потом обрабатывает следующий `..`. Дерево должно оставаться неизменным внутри одного прохода.

Собранный локально [групповой проверяющий модуль](../featureindex/inputs.cc) распознал перенаправление на другое жёсткое имя, появление отсутствовавшего файла и изменение содержимого. В двух опытах он оставил прежнюю подпись, когда изменился маршрут к тому же файлу или битая ссылка стала указывать на другое отсутствующее имя. Само по себе это ещё не доказывает ошибку компиляции. Более строгий обход видит обе перемены. Зато он отдельно требует проверки байтов и событий препроцессора.

[Команды выше](#reproduce-with-synthetic-files) создают только временные синтетические данные. Пробники выводят логические признаки без имён файлов и содержимого исходников.
