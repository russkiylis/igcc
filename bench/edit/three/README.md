# Qt 5.15 edits with GCC, igcc and Clang

[По-русски](#правки-в-qt-515)

How long does it take to get a new executable after a real change? The same 17-source [mini project](../qt/) uses C++20, Qt, QThread, PIMPL, Eigen and QCustomPlot headers. A clean build creates 18 objects including the generated moc unit. This is a small workload for testing changes between releases. Full Qt 6.8.2 has [separate measurements](../../../releases/0.4.0/github/).

![Four fresh edits on three machines](fresh.svg)

Times are in seconds. Each cell is the median of four Ninja runs, including the link. The last row adds the four edit medians. The shared header affects 16 objects and usually accounts for most of that sum. Compare individual rows for your workflow. The bold number is the lowest observed median or sum, with no significance claim.

### Ryzen 5 3600 · -j6

[Bars](ryzen.svg) · [Raw runs](ryzen.json)

| Scenario | GCC | igcc | igcc cache off | Clang | igcc time vs GCC |
|---|---:|---:|---:|---:|---:|
| Clean build | 12.940 | 10.204 | **10.077** | 15.837 | −21.1% |
| One .cpp | 3.361 | 2.572 | **2.553** | 4.295 | −23.5% |
| Four .cpp files | 3.812 | 2.982 | **2.958** | 4.551 | −21.8% |
| Private header | 3.799 | 2.991 | **2.940** | 4.556 | −21.3% |
| Shared header | 11.700 | 9.192 | **9.109** | 13.990 | −21.4% |
| Sum of four edit medians | 22.673 | 17.737 | **17.562** | 27.392 | −21.8% |

### Core i3 M 380 · -j2

[Bars](intel.svg) · [Raw runs](intel.json)

| Scenario | GCC | igcc | igcc cache off | Clang | igcc time vs GCC |
|---|---:|---:|---:|---:|---:|
| Clean build | 91.123 | 76.263 | **75.629** | 126.410 | −16.3% |
| One .cpp | 10.189 | 8.637 | **8.577** | 14.477 | −15.2% |
| Four .cpp files | 22.011 | 18.331 | **18.277** | 29.848 | −16.7% |
| Private header | 21.926 | 18.314 | **18.276** | 29.935 | −16.5% |
| Shared header | 86.823 | 73.066 | **72.546** | 119.355 | −15.8% |
| Sum of four edit medians | 140.948 | 118.349 | **117.677** | 193.615 | −16.0% |

### ARM64 VM · -j4

[Bars](arm.svg) · [Raw runs](arm.json)

| Scenario | GCC | igcc | igcc cache off | Clang | igcc time vs GCC |
|---|---:|---:|---:|---:|---:|
| Clean build | 27.732 | 28.468 | **26.385** | 26.878 | +2.7% |
| One .cpp | 2.824 | **2.701** | 2.729 | 2.817 | −4.3% |
| Four .cpp files | 5.948 | 6.074 | **5.517** | 5.635 | +2.1% |
| Private header | 6.620 | 5.773 | **5.492** | 6.292 | −12.8% |
| Shared header | 28.592 | 25.897 | 23.959 | **23.757** | −9.4% |
| Sum of four edit medians | 43.983 | 40.445 | **37.696** | 38.501 | −8.0% |

### Build configurations on the same Ryzen

![Rebuild time by configuration](configs.svg)

Only the CMake configuration changes. Each pair shows clean build / sum for new edits, in seconds, using default settings for igcc.

| Configuration | GCC | igcc | Clang |
|---|---:|---:|---:|
| [Debug](ryzen.json) | 12.940 / 22.673 | 10.204 / 17.737 | 15.837 / 27.392 |
| [Release](ryzen-release.json) | 11.624 / 20.204 | 8.941 / 15.413 | 15.606 / 26.907 |
| [RelWithDebInfo](ryzen-relwithdebinfo.json) | 12.941 / 22.515 | 10.197 / 17.675 | 15.865 / 27.334 |

### Variation in the VM

With four jobs the longest clean run of igcc took over three times as long as the shortest. We repeated the same sequence with [two jobs](arm-j2.json). Clean build medians include the observed range. We retained both series. Host conditions were not controlled between runs. Small differences here are inconclusive.

| Jobs | Compiler | Clean, s | Four edits, s |
|---|---|---:|---:|
| 4 | gcc | 27.732 (13.976–32.808) | 43.983 |
| 4 | igcc | 28.468 (11.762–36.024) | 40.445 |
| 4 | igcc-nocache | 26.385 (14.060–31.187) | 37.696 |
| 4 | clang | 26.878 (11.955–30.045) | 38.501 |
| 2 | gcc | 36.718 (35.630–41.278) | 53.794 |
| 2 | igcc | 32.232 (31.719–32.482) | 48.741 |
| 2 | igcc-nocache | 31.277 (28.649–33.568) | 48.846 |
| 2 | clang | 34.277 (33.811–35.883) | 51.714 |

### Method

The three-host comparison uses Debug. All configurations use Debian 13, Ninja and mold without PCH or unity. The charts show GCC 14.2, stock settings of igcc 0.4.0 and Clang 19.1.7. Tables also show igcc with `IGCC_CACHE=0`. Default igcc records misses in an isolated ccache. It serves no hits here. Cache lookup, compression and storage may change the result. The disabled mode also measures a complete compiler invocation.

Each round builds from scratch, changes one source, then four sources, then a private header and finally a shared header. All modes see the same revisions. The order is shuffled per scenario and reversed in the following round. Each build must produce the expected objects and the running program must return the expected numeric result. CMake configuration and execution checks are outside the timer. These checks do not establish byte identity across compilers.

[Run and verify](#повторение)

## Правки в Qt 5.15

Сколько ждать готовой программы после новой правки? Используем [мини-проект](../qt/) из 17 исходников с C++20, Qt, QThread, PIMPL, Eigen и заголовками QCustomPlot. С учётом файла от moc при сборке с нуля получается 18 объектов. Для полного Qt 6.8.2 есть [свои результаты](../../../releases/0.4.0/github/).

![Четыре новые правки на трёх машинах](fresh-ru.svg)

В таблице время в секундах. Каждая ячейка содержит медиану четырёх запусков Ninja вместе с линковкой. В последней строке сложены четыре медианы для свежих правок. Общий заголовок затрагивает 16 объектов и обычно занимает большую часть суммы. Для своей работы смотри соответствующую строку. Жирным отмечено минимальное время без утверждения о статистической значимости разницы.

### Ryzen 5 3600 · -j6

[Полоски](ryzen-ru.svg) · [Замеры](ryzen.json)

| Сценарий | GCC | igcc | igcc без кеша | Clang | Время igcc к GCC |
|---|---:|---:|---:|---:|---:|
| С нуля | 12,940 | 10,204 | **10,077** | 15,837 | −21,1% |
| Один .cpp | 3,361 | 2,572 | **2,553** | 4,295 | −23,5% |
| Четыре .cpp | 3,812 | 2,982 | **2,958** | 4,551 | −21,8% |
| Частный заголовок | 3,799 | 2,991 | **2,940** | 4,556 | −21,3% |
| Общий заголовок | 11,700 | 9,192 | **9,109** | 13,990 | −21,4% |
| Сумма медиан четырёх правок | 22,673 | 17,737 | **17,562** | 27,392 | −21,8% |

### Core i3 M 380 · -j2

[Полоски](intel-ru.svg) · [Замеры](intel.json)

| Сценарий | GCC | igcc | igcc без кеша | Clang | Время igcc к GCC |
|---|---:|---:|---:|---:|---:|
| С нуля | 91,123 | 76,263 | **75,629** | 126,410 | −16,3% |
| Один .cpp | 10,189 | 8,637 | **8,577** | 14,477 | −15,2% |
| Четыре .cpp | 22,011 | 18,331 | **18,277** | 29,848 | −16,7% |
| Частный заголовок | 21,926 | 18,314 | **18,276** | 29,935 | −16,5% |
| Общий заголовок | 86,823 | 73,066 | **72,546** | 119,355 | −15,8% |
| Сумма медиан четырёх правок | 140,948 | 118,349 | **117,677** | 193,615 | −16,0% |

### ARM64 VM · -j4

[Полоски](arm-ru.svg) · [Замеры](arm.json)

| Сценарий | GCC | igcc | igcc без кеша | Clang | Время igcc к GCC |
|---|---:|---:|---:|---:|---:|
| С нуля | 27,732 | 28,468 | **26,385** | 26,878 | +2,7% |
| Один .cpp | 2,824 | **2,701** | 2,729 | 2,817 | −4,3% |
| Четыре .cpp | 5,948 | 6,074 | **5,517** | 5,635 | +2,1% |
| Частный заголовок | 6,620 | 5,773 | **5,492** | 6,292 | −12,8% |
| Общий заголовок | 28,592 | 25,897 | 23,959 | **23,757** | −9,4% |
| Сумма медиан четырёх правок | 43,983 | 40,445 | **37,696** | 38,501 | −8,0% |

### Тот же Ryzen с оптимизацией

![Как меняется время пересборки на Ryzen](configs-ru.svg)

Поменяли только профиль CMake. В таблице секунды для обычного igcc и двух других компиляторов. В каждой паре слева чистая сборка, справа сумма для новых правок.

| Режим | GCC | igcc | Clang |
|---|---:|---:|---:|
| [Debug](ryzen.json) | 12,940 / 22,673 | 10,204 / 17,737 | 15,837 / 27,392 |
| [Release](ryzen-release.json) | 11,624 / 20,204 | 8,941 / 15,413 | 15,606 / 26,907 |
| [RelWithDebInfo](ryzen-relwithdebinfo.json) | 12,941 / 22,515 | 10,197 / 17,675 | 15,865 / 27,334 |

### Разброс времени в виртуальной машине

С четырьмя заданиями одинаковая сборка igcc менялась по времени больше чем втрое. Проверили отдельно [два задания](arm-j2.json) с теми же программами и порядком. Слева медиана чистой сборки, в скобках минимум и максимум, справа сумма для правок. Оба прогона оставлены в отчёте. Различия среды между прогонами не контролировались. По небольшим разрывам в такой серии нельзя надёжно ранжировать компиляторы.

| Задания | Компилятор | С нуля, с | Четыре правки, с |
|---|---|---:|---:|
| 4 | gcc | 27,732 (13,976–32,808) | 43,983 |
| 4 | igcc | 28,468 (11,762–36,024) | 40,445 |
| 4 | igcc-nocache | 26,385 (14,060–31,187) | 37,696 |
| 4 | clang | 26,878 (11,955–30,045) | 38,501 |
| 2 | gcc | 36,718 (35,630–41,278) | 53,794 |
| 2 | igcc | 32,232 (31,719–32,482) | 48,741 |
| 2 | igcc-nocache | 31,277 (28,649–33,568) | 48,846 |
| 2 | clang | 34,277 (33,811–35,883) | 51,714 |

### Методика

На трёх машинах сравниваем Debug. Во всех режимах используем Debian 13, Ninja и mold. PCH и unity выключены. На графиках показаны GCC 14.2, штатный igcc 0.4.0 и Clang 19.1.7. В таблицах добавлен igcc с `IGCC_CACHE=0`. Штатный igcc заполняет отдельный ccache. В этом опыте все запросы заканчиваются промахом. Проверка, упаковка и запись объектов могут отнимать время. Пользу возврата к старой версии измеряем [отдельно](../README.md#отмена-правок-и-тёплый-кеш).

Каждый круг начинаем со сборки с нуля, затем меняем один исходник, четыре исходника, частный заголовок и общий заголовок. Все режимы получают одинаковые изменения. Для каждого сценария перемешиваем порядок и в следующем круге обращаем его. После каждого запуска сверяем затронутые объекты и численный ответ программы. Настройка CMake и проверка результата проходят вне таймера. Побайтовую идентичность между компиляторами здесь не проверяем.

### Повторение

Выполняй из корня репозитория. `UPSTREAM` указывает на каталог с исходниками QCustomPlot. Подставь число заданий своего стенда. Для дополнительных замеров на Ryzen меняли `--config Debug` на `--config Release` и `--config RelWithDebInfo`. Результаты записывай в новый файл. Сценарий запускает CMake во временном дереве и удаляет его после проверки.

~~~sh
export UPSTREAM=/path/to/upstream
python3 -B bench/edit/run.py my-qt-edits.json --kind qt --units 17 --jobs 6 \
  --rounds 4 --config Debug --linker mold --steps clean local spread private public \
  --modes gcc igcc igcc-nocache clang
python3 -B bench/edit/verify.py my-qt-edits.json
python3 -B bench/edit/score.py my-qt-edits.json

# Сверка опубликованных измерений, таблиц и графиков без компиляции
python3 -B bench/edit/three.py
~~~
