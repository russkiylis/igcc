# Timed rebuilds with a shared Qt index

[Run the same experiment](README.md) · [По-русски](#по-русски) · [Aggregate data](results.json)

**2.31× on a change that affected the binary outputs.** The `datestring` edit required six of the 47 original GCC invocations. The chart shows medians across two opposite orders, from setup through Ninja exit including the archive and link.

~~~text
GCC 16.2           ████████████████████████   9.54 s
Per-command cache  ████████████               4.66 s
Group index        ██████████                 4.13 s
~~~

### The same edit with two jobs

| Ninja jobs | GCC | Per-command cache | Group index | GCC / index |
|---:|---:|---:|---:|---:|
| 2 | 29.636 s | 6.590 s | 6.088 s | **4.87×** |
| 12 | 9.537 s | 4.663 s | 4.126 s | **2.31×** |

The 12-job build still finishes sooner. The two-job control has much more waiting time to remove. In both cases 41 of the same 47 commands were eligible. A few remaining expensive compilations limit how much the higher job count can help. [Critical path](../featureparallel/CRITICAL.md)

The two-job replication used format 3, recording each launch order and checking the identity of all timed restorations against a separate replay. The original GCC build took 29.616 s. Recording took 31.956 s plus 93 ms to seal and 675 ms for the index. The extra cost was about 3.11 s before the independent validation run. To repeat, use the [run instructions](README.md) with a fresh directory, `--jobs 2 --pairs 2 --edits QT_FEATURE_datestring` for both commands and the same checker binary. Only the final row of the JSON file is from this replication.

### Twelve-job results

Debian amd64, Ryzen 5 3600, GNU C++ 16.2, Qt 6.8.2, QmlPuppetCommunication, Debug, CMake + Ninja `-j12`. No PCH, unity build, compiler daemon or separate object cache. One change per run, using a read-only cache of the original inputs. Changed refers to GCC's output bundle relative to its original build. Each ratio below divides the two displayed time columns before rounding.

| Edit | Hits | Changed | GCC s | Batch s | Index s | GCC / index | Old → new lookup (ms) |
|---|---:|---|---:|---:|---:|---:|---:|
| `touch` | 47 | no | 9.473 | 1.233 | 0.795 | 11.91× | 548.59 → 120.54 |
| `datestring` | 41 | yes | 9.537 | 4.663 | 4.126 | 2.31× | 597.86 → 106.24 |
| `itemmodel` | 0 | yes | 9.532 | 9.878 | 9.521 | 1.00× | 134.58 → 0.53 |
| `filesystemwatcher` | 44 | no | 9.492 | 2.765 | 2.177 | 4.36× | 637.37 → 115.99 |
| `cxx11_future` | 44 | no | 9.535 | 2.739 | 2.178 | 4.38× | 634.11 → 110.14 |
| `timezone` | 44 | no | 9.519 | 2.747 | 2.190 | 4.35× | 638.25 → 110.11 |
| `itemmodel` | 0 | yes | 9.515 | 9.853 | 9.551 | 1.00× | 134.82 → 0.52 |
| `transposeproxymodel` | 44 | no | 9.481 | 2.695 | 2.182 | 4.34× | 635.00 → 116.69 |

The first three cases are controls. The final five repeat the [previously selected sample](../featureholdout/RESULTS.md) with an independent cache population. Both orders together took **95.085 s with GCC, 41.595 s with the per-command cache and 36.556 s with the index**. That's 2.60× vs GCC and 12.1% less elapsed time than the per-command checks. The four winning edits in that set had unchanged products. The `itemmodel` edit required every compiler invocation and cost 0.39% extra. In both orders the launcher remained in the Ninja graph but used GCC directly without starting the cache dispatcher.

### Initial cost

| One original graph | GCC | Trace and record | Seal | Native index | Total recording cost above GCC |
|---|---:|---:|---:|---:|---:|
| Controls | 9.527 s | 10.721 s | 94 ms | 681 ms | +1.969 s |
| Five switches | 9.526 s | 10.638 s | 93 ms | 680 ms | +1.885 s |

These are single measurements per graph. Building the cache was **slower** than compiling the original once. We separately paid another full build to validate each recording. That measurement control is required by this harness and excluded from the cost columns. The largest group of verified live objects occupied 43,296,664 bytes, excluding Python, the checker process and filesystem cache. The whole fixture needs more memory.

### What the records mean

`results.json` contains the numeric summaries from [verify_index.py](verify_index.py), with the edit order added. Times are in nanoseconds. `initial` contains control, seed, seal and index. `total` sums elapsed time across all orders and edits for GCC, batch and index respectively. Each `cases` row contains hits, changed (0/1), median GCC/batch/index times, median batch/index lookup times, maximum live object bytes, number of attempts and number of index wins over GCC. The two-run median is the arithmetic mean. Each saved count also passed an off-clock comparison of exact cache decisions against the previous method.

The initial twelve-job format-2 report identifies the original holdout code and the content-addressed index. It does not pin the entire experiment program, store each launch order or embed every object's bytes. An offline check of this summary can reproduce the arithmetic only. Use the [runner](README.md) to reproduce the actual checks. An unchanged timestamp-only rewrite is different from a no-op. The latter launches zero compile edges and is required separately after each measured step.

## По-русски

**При двух задачах Ninja ту же пересборку ускорили с 29,64 до 6,09 с, в 4,87 раза.** Это два повтора в противоположных порядках, с проверкой всех восстановленных пар объекта и зависимостей. Подготовка кеша добавила около 3,11 с к первой сборке. При 12 задачах общее время ниже, потому что шесть обязательных компиляций могут идти одновременно.

**После правки `datestring` изменился результат сборки.** Из 47 объектов шесть пришлось собрать заново. Получилось 9,54 → 4,13 с с архивом и линковкой, ускорение в 2,31 раза. Сам поиск по кешу ускорился с 598 до 106 мс. Для всей сборки это экономит около половины секунды относительно предыдущего кеша.

В таблице для 12 задач три первых строки служат для контроля. У `touch` поменяли только время записи, содержимое оставили прежним. При `itemmodel` нужны все объекты, поэтому быстрый путь сразу уступает обычному GCC. Столбец Changed показывает, изменился ли результат обычной сборки после правки.

На пяти следующих правках два прогона в разном порядке суммарно заняли 95,085 с у GCC и 36,556 с с индексом. Это **в 2,60 раза быстрее**. Четыре из этих пяти переключателей не изменили выходные файлы. При `itemmodel` пришлось собрать всё заново с затратой лишних 0,39% времени. Все строки относятся к одной библиотеке и одной исходной версии. Они не моделируют цепочку последовательных изменений в рабочем проекте.

Чтобы получить такой кеш, к первой сборке добавились 1,88–1,97 с. На стенде отдельно запускали полную контрольную сборку для сверки. Её время в эту разницу не входит. В `ig++` из релиза общий индекс пока не используется.
