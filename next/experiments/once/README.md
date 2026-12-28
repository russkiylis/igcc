# Skipping files without a once-only mark in libcpp

**The time saved in three Qt Creator inputs was only 0.7–2.3 ms per preprocessing pass.** We kept this out of both Debian packages. It is useful for studying a large synthetic worst case, but the result does not justify changing the default compiler. [По-русски ↓](#по-русски)

After the first `#pragma once`, GCC 16.2's `has_unique_contents` searches the list of known files. It can compare the bytes of an older marked file with matching size and timestamp to detect copies under different paths. [The prototype](links.inc) links marked files in the original order. The head is always visited. `#import` still scans the full list. A late mark may require a walk to insert it at the right position. Each file structure grows by one pointer.

| Input | Candidate entries¹ | With links¹ | Control | Links | Wins in 20 pairs |
|---|---:|---:|---:|---:|---:|
| 1 marked header, 4,095 ordinary guards | 8,398,845 | 8,190 | 62.88 ms | 33.09 ms | 20 |
| 4,096 marked headers | 8,398,845 | 8,390,655 | 103.42 ms | 103.13 ms | 14 |
| Qt Creator `settings.cpp` | 329,136 | 9,494 | 229.17 ms | 226.85 ms | 19 |
| Qt Creator `messagemanager.cpp` | 212,718 | 4,336 | 203.70 ms | 202.21 ms | 20 |
| Qt Creator lexer sample | 89,415 | 1,625 | 125.54 ms | 124.83 ms | 18 |

¹ Entries a full candidate scan would visit before any early return. Recorded separately. An untimed check walks the original and shortened lists together and stops on any order difference.

[Raw data](results/timing.json.gz) from the same instrumentable experimental `cc1plus` with indexing off and on, one job, 20 interleaved pairs per input. Medians include process startup with `-E -o /dev/null`. The counter walk was off during timings. Both arms have the extra pointer and a mode switch. These numbers isolate the lookup algorithm and exclude parsing, code generation, assembly and linking.

The preprocessed bytes, dependency output and diagnostics matched released igcc and the untimed check. [Extra cases](edges.py) cover hard links, symlinks, copied content, imports, late marks, byte order marks and `#embed`. Run `python3 -B next/experiments/once/verify.py` from the repository to audit the evidence offline. For a private build with the prepared exp2 tree use `bash next/experiments/once/build "$WORK" "$OUT" --instrument`. The measurement scripts take `"$OUT/cxx"` and the pinned Qt Creator archive for the [speed test](screen.py). Set `--pairs 20`.

# По-русски

**На трёх примерах Qt Creator удалось сэкономить всего 0,7–2,3 мс на препроцессоре.** Оба пакета Debian оставили без этой правки.

После первого `#pragma once` GCC ищет среди ранее встреченных файлов возможные копии заголовка под другим именем. При совпадении размера и времени изменения он может прочитать и сравнить содержимое. В [прототипе](links.inc) у файла появился дополнительный указатель на следующий отмеченный файл. Порядок сохранили. Голову списка проверяем всегда, для `#import` обходим прежний список целиком. Если отметка появилась после подключения других заголовков, приходится искать место для её вставки.

В таблице показаны число элементов при полном обходе до возможного раннего выхода, медианы в миллисекундах и число побед из 20 пар. Счётчики собирали отдельно. В этом режиме программа сверяет порядок кандидатов в обоих списках. На специально подобранной смеси из одного `#pragma once` и 4 095 обычных защит от повторного включения получилось **1,90×**. Когда все 4 096 заголовков помечены, выигрыш почти исчезает.

[Замеры](results/timing.json.gz) включают запуск процесса и `-E -o /dev/null`. Порядок чередовался, один поток, тот же исполняемый файл в обоих режимах. В обеих версиях структура файла уже содержит дополнительный указатель. Ускорение всего компилятора по этой таблице оценить нельзя.

Проверили текст после препроцессора, зависимости и сообщения относительно выпущенного igcc. [Отдельные примеры](edges.py) охватывают ссылки, одинаковые копии, `#import`, позднюю установку отметки, BOM и `#embed`. Для проверки результатов без сети запусти `python3 -B next/experiments/once/verify.py` из корня репозитория.
