# Can libcpp return a macro buffer to its own pool?

**The change saved about 2 ms per preprocessing job in Qt Creator. At the object-file stage the difference was under 0.2%.** Both changes remain outside igcc packages. [По-русски ↓](#по-русски)

[Two release sites](generate.py) in GCC 16.2's `libcpp/macro.cc` discard storage for macro arguments and expansion contexts. The [test policy](buffers.inc) puts a single unchained buffer of at most 8 KiB back on an empty free list. The usual allocation code checks the size and resets the cursor. This reuses storage only. No macro value, token sequence, object or source position is memoized.

| Input | Preprocess | With C++ parsing | Through assembly | Control object time |
|---|---:|---:|---:|---:|
| 20,000 synthetic macro expressions | −3.80% | — | — | — |
| Qt Creator `settings.cpp` | −0.86% | −0.02% | +0.01% | 20,425.5 ms |
| Qt Creator `messagemanager.cpp` | −1.12% | −0.10% | −0.11% | 1,760.6 ms |
| Qt Creator lexer | −1.51% | −0.25% | −0.18% | 668.0 ms |

Percentages compare the two sites enabled together with both disabled, using the median of within-round elapsed time ratios minus one. Negative values mean less time. Each column starts from the original source. Counts in `settings.cpp` were 19,599 returns out of 19,599 argument-buffer calls and 33,099 out of 58,295 context-buffer calls. Counts show how often storage was returned to the pool. They cannot establish how often it was subsequently reused or how much memory was saved.

## Measurement

Debian 13 amd64, Ryzen 5 3600, one job. A single ThinLTO compiler image built with the exp2 profile before BOLT tests four modes. After one warmup in each mode, a four-round order balances both positions and which variant ran immediately before another. Each input gets 12 rounds of [preprocessing and syntax checking](results/front.json.gz) and the three real inputs get four rounds of [object builds](results/object.json.gz). Timers include process launch with `-E -o /dev/null`, `-fsyntax-only` or `-c -o /dev/null`. No link, PCH or object cache. The machine may have other work.

After timing, a counting run and released exp2 join all four modes. Compare byte hashes of preprocessed output, objects where applicable, raw dependencies and diagnostics, plus the exit code. Only the counter line is removed. [Another 33 cases](edges.py) cover nested macros, large buffers, token pasting, warnings and errors. The data do not establish general compatibility or peak memory savings.

## Reproduce

The first two checks work offline. To repeat the measurements use a private [native exp2 build](../../BUILD.md) with the matching installed compiler, `WORK/src-igcc`, `WORK/native/optimized` and `WORK/native/compiler.profdata`. Set `CREATOR` to the [pinned Qt Creator archive](../siblings/) and `OUT` to a new path.

```sh
p=next/experiments/recycle
python3 -B "$p/test_recycle.py"
python3 -B "$p/verify_recycle.py"
python3 -B "$p/verify_recycle.py" --source "$WORK/src-igcc"
JOBS=2 bash "$p/build" "$WORK" "$OUT"
python3 -B "$p/screen.py" "$OUT/cxx" "$CREATOR" "$OUT/front.json.gz" --rounds 12 --stages pp parse
python3 -B "$p/screen.py" "$OUT/cxx" "$CREATOR" "$OUT/object.json.gz" --rounds 4 --stages object
python3 -B "$p/edges.py" "$OUT/cxx" "$OUT/edges.json.gz"
```

## По-русски

**На исходниках Qt Creator удалось сэкономить около 2 мс на препроцессоре. При сборке до объектного файла разница в обе стороны меньше 0,2%.** В пакет эту правку не включили.

В двух местах GCC освобождает буферы под аргументы макроса и контекст его раскрытия. Мы возвращаем в пустой список свободных буферов один блок размером до 8 КиБ, если он не связан с другими блоками. При следующем запросе обычный код проверяет размер и сбрасывает курсор. Указатели, значения макросов и координаты заново вычисляются для каждого случая.

В `settings.cpp` подходящими оказались все 19 599 буферов аргументов и 33 099 из 58 295 освобождаемых буферов контекста. Это число возвратов в список. Сколько раз блок потом пригодился и сколько памяти удалось сэкономить, здесь не измеряли.

В таблице выше показано изменение времени с обеими правками. Минус означает, что компиляция стала быстрее. В каждом столбце работа начинается с исходника. В первом замерили только препроцессор, во втором добавили разбор C++, в третьем дошли до ассемблера. Для 20 тысяч специально подобранных выражений выигрыш составил 3,8% на препроцессоре. Время полной компиляции на этом искусственном примере не измеряли.

На Ryzen 5 3600 в Debian 13 работал один процесс компиляции. Все варианты запускались одним и тем же файлом компилятора. По очереди включали только первую правку, только вторую, обе или ни одной. После прогрева сняли 12 серий для препроцессора и разбора и ещё четыре для сборки объектов. Для каждого файла посчитали медиану отношений внутри серий. Линковку не замеряли.

После замеров сравнили результаты с отдельным режимом счётчиков и выпущенным exp2. Проверили выход препроцессора, объекты реальных файлов, зависимости, сообщения и коды завершения. Ещё в [33 случаях](results/edges.json.gz) совпали в том числе предупреждения и ожидаемые ошибки. [Команды для повторения](#reproduce)
