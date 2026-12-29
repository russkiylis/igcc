# How far should a C++ parser read before an edit?

**Even with the edit location known in advance, retaining almost the whole source saved about 4.9% on five changes to addkitoperation.cpp.** Keeping the header state remains the default. A later checkpoint takes more input, costs more to prepare and excludes changes before that point. [По-русски](#по-русски)

### One file, two places to stop

Both sides used precisely the same [lab3 parser](../../editor/). In the reference condition the parent stopped after the initial includes. In the other it kept reading through complete declarations before the first possible edit. We chose the later point by hand from the actual changes. The compiler worker still had to finish the translation unit, instantiate templates, process deferred declarations and emit code. A shortcut in the source does not have the same effect on all those stages.

| Input | Header stop | Later stop / bytes | Five edits, usual | Five edits, later | Paired change | Complete session change |
|---|---:|---:|---:|---:|---:|---:|
| main | 922 | 1417 / 7002 | 3.0402 s | 3.0257 s | −0.43% | −0.34% |
| main with debug info | 922 | 1417 / 7002 | 4.0241 s | 4.0127 s | −0.27% | −0.13% |
| addkitoperation | 539 | 26451 / 26624 | 2.8639 s | 2.7237 s | −4.90% | −3.27% |
| getoperation | 185 | 3627 / 4078 | 1.6092 s | 1.5621 s | −2.91% | −1.73% |
| QtConcurrent, early | 201 | 938 / 4967 | 5.0640 s | 5.0443 s | −0.39% | −0.19% |
| QtConcurrent, promise | 201 | 4537 / 4967 | 5.0574 s | 4.8865 s | −3.37% | −2.27% |

Times are medians of four runs in seconds. Both change columns use the median of the four ratios. Each pair used a new parent per side. Orders were AB, BA, BA, AB. The edit column sums five compiler and assembler invocations. The complete column also includes setup, the original compile, source writes between steps, collecting results and closing the parser. A setup cost can move the overall result in either direction. No CMake build, library update or link is included.

* The first four tasks use [Qt Creator 16.0.1](https://github.com/qt-creator/qt-creator/tree/v16.0.1/src/tools/sdktool) and the actual sdktool options. Two versions of main use identical bytes with different debug settings.
* The last two use one [Qt 6.8.2 QtConcurrent source file](https://github.com/qt/qtbase/blob/f1136de66638060b8a1ab9bc0cdf1a91dcb5ec01/tests/auto/concurrent/qtconcurrenttask/tst_qtconcurrenttask.cpp). The earlier group changes five different C++ constructs. The later group varies a promise argument and its expected answer. The groups do different work. Only the two checkpoint positions **within each row** are directly comparable.
* All tests used a shared Debian 13 amd64 host with a Ryzen 5 3600 and two available CPU threads. There was one compilation at a time. No PCH, unity build or object cache. The initial [pilot](results/pilot.json.gz) was excluded.

After timing, all 288 compiler outputs matched their 36 fresh ig++ exp2 references, including objects, dependency files, diagnostics and exit status. Each of six additional workers rejected an edit before its cut and then compiled a valid edit correctly. The quick pilot had 36 more results and 18 controls. These checks cover the tested checkpoints. Stopping at an arbitrary line within an unfinished scope requires other work. [Parser notes](../../review/#что-можно-сохранить-к-моменту-правки) · [Raw measurements](results/full.json.gz)

### Reproduce

Run the first two commands offline with Python 3.11 or later. Optionally pass `--sdk` and `--qt` to the verifier to re-create every source edit. For new timings set `lab` to the extracted lab3 root, `creator` to the pinned Creator archive, `qt` to the source below, `trees` to the pinned bare Qt repositories and `output` to a new file. Use the same [Qt and gcc inputs](../focus/) in a private Debian environment.

```sh
p=next/experiments/depth
python3 -B "$p/test_depth.py"
python3 -B "$p/verify_depth.py"
git --git-dir "$trees/qtbase.git" show \
  f1136de66638060b8a1ab9bc0cdf1a91dcb5ec01:tests/auto/concurrent/qtconcurrenttask/tst_qtconcurrenttask.cpp > "$qt"
python3 -B "$p/timing_depth.py" "$lab/usr/lib/igcc-lab/cxx" "$creator" "$qt" "$output" --rounds 4 --steps 6
```

## По-русски

**Попробовали оставить в памяти ещё и готовые объявления до места будущей правки.** Для `addkitoperation.cpp` удалось остановиться после 26 451 байта из 26 624. Впереди осталось всего 173 байта. На пяти правках это сэкономило около 4,9% времени. В `main.cpp` меняли код ближе к началу, там разница меньше половины процента.

Место остановки выбрали заранее, зная все будущие правки. В реальном редакторе этого преимущества нет. Чтобы подготовить позднюю точку, нужно сначала прочитать дополнительный код. При изменении текста выше этой точки состояние уже нельзя использовать. Инстанцирование шаблонов, отложенные функции и генерация кода всё равно занимают время в конце компиляции. Оставляем в обычной сессии границу после заголовков.

В [таблице](#one-file-two-places-to-stop) указаны смещения в байтах и медианы четырёх пар запусков. Время в двух основных столбцах включает компиляцию и ассемблер после пяти правок. Последний столбец включает также запуск, исходную компиляцию, запись изменений и закрытие процесса. Проценты посчитаны по отношениям внутри пар. Для двух последних строк менялись разные участки одного теста QtConcurrent. Сравнивать варианты нужно внутри строки.

По окончании замеров все 288 результатов совпали с 36 независимыми контрольными компиляциями. Для каждой из шести задач отдельно сдвинули исходник до запомненной границы. Компилятор отказался от устаревшего состояния и правильно собрал следующую допустимую правку. Линковку, CMake, PCH и кеш объектов в этом опыте не использовали. [Код опыта](timing_depth.py) · [Проверка результатов](#reproduce)
