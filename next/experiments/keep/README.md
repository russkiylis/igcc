# Pay for the selected file's parser during the build

**First edit with linking in sdktool, 1.844 s → 0.870 s.** All four pairs favoured retaining the parser for `main.cpp`. The clean build took 0.28 s longer by median. [По-русски](#по-русски)

The [lab4 follow-up](../../results/repeatability/) found that the first edit can cost more than compiling normally with ig++ exp2. This test lets the user identify a likely file in advance. Its first real compilation gets a dedicated parser. One additional idle process stays in memory, about 311 MiB resident here. There is no extra warm-up compilation. Build parallelism stays at two jobs.

| sdktool, `-O0 -g` | Clean build | First edit | All 12 edits | Entire session |
|---|---:|---:|---:|---:|
| lab4, `--overlap` | 11.870 s | 1.844 s | 11.045 s | 23.024 s |
| Same with retained `main.cpp` | 12.150 s | 0.870 s | 10.159 s | 22.426 s |

The first edit is included in the series. Each column is a separate median over [four pairs](results/pairs.json.gz). The last column also includes shutdown. Every edit linked the executable. We checked the object and executable signatures and ran a [separate verification with the ordinary compiler](results/checked.json.gz). One Ryzen 5 3600, two CPU threads, Debian 13, Qt 6.8.2, no PCH or object cache. This pays off only if the right file is chosen and the parser can be reused.

On an amd64 test host with [lab4](../../debug/) and its own configured build directory, try `python3 -IB keep.py /path/to/main.cpp /path/to/build -j2 --overlap`. The [experiment](keep.py) affects only this process. Check the stored evidence with `python3 -B test_keep.py` and `python3 -B verify_keep.py`.

## По-русски

**Первая правка с линковкой заняла 0,870 с вместо 1,844 с.** Во всех четырёх парах получилось быстрее. Медиана чистой сборки выросла с 11,87 до 12,15 с. Вместе с двенадцатью правками и завершением всего сеанса вышло 22,43 с вместо 23,02 с.

При первой сборке выбранного `main.cpp` сохраняем состояние компилятора в отдельном спящем процессе. Он занял около 311 МиБ резидентной памяти. Для других файлов остаются обычные процессы lab4. Параллельность сборки по-прежнему `-j2`. Если выбранный файл так и не поменять, за хранение его состояния придётся заплатить без пользы.

Проверены объектные файлы и программа после линковки. Отдельно выполнили прогон с обычным компилятором для проверки каждого повторного использования. Замер на одном проекте и одной машине. В базовой поставке lab4 эта возможность доступна только через экспериментальный [сценарий](keep.py) из репозитория.
