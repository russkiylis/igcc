# Register allocation in GCC 16.2

Skipping 15,488 out of 34,992 alternative scans saved about **0.11%** of elapsed compilation time in this trial. The four experimental changes stay out of the packages. See [По-русски](#по-русски).

[Profiling](../pass_cost/) identified the integrated register allocator (IRA) as a substantial part of work on one resumed file. Here we tested much narrower pieces in `gcc/ira-costs.cc` using full driver invocations. The profile and the timings cover different amounts of work.

| Translation unit | Skip empty | Reuse sets | Both | Short copy | Empty equivalences | Both latter changes |
|---|---:|---:|---:|---:|---:|---:|
| sdktool main | −0.214% | +0.009% | −0.190% | +0.062% | +0.077% | +0.007% |
| sdktool addkitoperation | −0.195% | −0.029% | −0.155% | −0.017% | −0.010% | +0.062% |
| QtConcurrent | −0.041% | +0.065% | −0.038% | +0.043% | +0.091% | −0.007% |
| Qt Creator lexer | +0.044% | −0.063% | −0.094% | −0.014% | −0.057% | −0.019% |
| Median of 32 pairs | −0.108% | −0.011% | −0.118% | +0.019% | +0.005% | +0.006% |

Negative means faster. Each group of three columns was compared with its own control in the same executable. We used one job, an untimed warm-up, then eight rounds per file with balanced positions and consecutive pairs. No PCH, object cache or live compiler. The control also contains the policy branches. These small differences cannot establish the benefit of a production build.

* **Empty** keeps the special move path and address processing. Skip the final constraint walk on recognized instructions with no direct pseudo-register, no subregister and no dump. The caller and the final accumulation in `record_reg_classes` only use costs for pseudo-registers.
* **Sets** keeps 32 results of register-class restriction within one IRA table. Compare all inputs, including target exclusions. Independently recompute every hit outside the timing runs. The lexer provided 1,278 of the 1,300 hits.
* **Short** copies only active bytes into an equally sized allocation. Just 16,368 of 2,191,616 bytes in four inputs were unnecessary.
* **Equivalences** keeps the final block mapping and skips instruction visits if no bits are set. None of the four files hit this branch. [An extra program](paths.cc) covers it at three optimization settings, including 437 skipped blocks with `-O2 -fPIC`. This is a coverage check only.

In independent runs, object files, dependencies, diagnostics and exit status matched the released exp2 compiler. The extra program also matched a separate calculation at four input values, for three settings and nine compiler modes (108 executions). This cannot exclude target-specific side effects elsewhere in IRA.

## Recheck

From this directory, with Python 3.10+ and a C++17 compiler, run

```sh
python3 -B test_ira.py
python3 -B verify_ira.py
# Optional, with the unpacked GNU GCC 16.2.0 distribution
python3 -B verify_ira.py --source /path/to/gcc-16.2.0
```

To repeat on Linux amd64 with matching [exp2](../../BUILD.md), a [prepared native tree](../../lab/prepare) and the pinned Qt sources, run as an ordinary user. The build copies the backend archive before replacing one member. Keep the experiment in a new private directory.

```sh
bash build "$work" "$work/ira"
for test in ira trim
do
  python3 -B "time_$test.py" "$work/ira/cxx" "$creator_archive" "$qt_task_source" "$work/$test.json.gz" --rounds 8
done
python3 -B cover.py "$work/ira/cxx" "$work/cover.json.gz"
```

## По-русски

Внутри GCC есть этап выбора регистров процессора. Для каждой инструкции компилятор оценивает, где дешевле хранить значения. Мы [разобрали 38 определений](../../review/notes.tsv) и проверили четыре способа упростить работу в `ira-costs.cc`.

Самая полезная идея сработала на `main.cpp` из sdktool во всех восьми парах. Там удалось пропустить 4 564 из 11 369 обходов вариантов инструкции. Учёт адресов остаётся, а конечные оценки без потребителей можно пропустить. На компиляции файла целиком экономия составила около **0,21%**, примерно три миллисекунды. По четырём файлам медиана 32 пар составила **0,11%**. Этого пока мало для изменения поставляемого компилятора.

В таблице выше минус означает сокращение времени. Первые три столбца сравнивают пропуск лишних обходов, повторное использование ограничений регистров и сочетание этих изменений. Последние три проверяют сокращение копий, пропуск инструкций при пустом списке эквивалентностей и сочетание двух приёмов. У каждого опыта свой контроль внутри одного исполняемого файла. Время включает обычный запуск компилятора без сессий, PCH и кеша, с одним заданием. Восемь повторов на файл с чередованием порядка.

Быстрая таблица почти целиком пригодилась одному лексеру. Сокращение копий сэкономило менее 1% копируемых байтов. Пустой список эквивалентностей на четырёх входах Qt вообще не встретился. Для этой ветки написали [отдельную программу](paths.cc). На ней проверили и обычный, и сокращённый путь. Проверки результатов шли после замеров. Во всех испытанных вариантах совпали объекты, зависимости, диагностика и код возврата. У отдельной программы проверили 108 запусков. Данных для переноса на все проекты и процессоры пока нет.
