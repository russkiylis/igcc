# Can retraining recover an apparent compiler regression?

**Retraining corrected all 13 stale BOLT profiles. The resulting compiler still took 1.02% longer than the unmodified control with its original profile.** We kept the published compiler unchanged. [По-русски](#по-русски) · [Recorded trials](results/)

The [terminal node change](../terminal/) bypasses nine kinds of leaf while walking a C++ tree. It had helped before BOLT. When the source changes, a profile captured on an earlier executable can point at outdated functions. This test separates two questions. Does retraining help the new code? Does that result beat the original compiler?

| Variant compared with control | Original flags, 72 pairs | Additional -O2, 16 pairs |
|---|---:|---:|
| New code vs original code, both with previous profile | +1.76% | +1.24% |
| Original code retrained vs original code with previous profile | +1.29% | +1.64% |
| New code retrained vs new code with previous profile | −0.76% | −0.01% |
| New code retrained vs original code retrained | −0.35% | −0.43% |
| New code retrained vs original code with previous profile | +1.02% | +1.28% |

Each cell is the median paired change in elapsed time. Negative means faster. Against the retrained control, the new code won 38 of 72 pairs with original flags and 16 of 16 with extra `-O2`. Against the previous layout it won 28 of 72 and 0 of 16. Optimizing relative to a weaker control would overstate the benefit.

Both new profiles use the same training inputs and `--instrument-hot-only`, using the original profile to select functions. With the earlier profile the edited executable had 13 stale functions representing 5,566,028 samples. Both retrained variants had zero. [Profile generation](train) · [Control](../plain/) · [Timing](time_profile.py)

One AMD64 host. A common GCC 16.2 driver invoked each compiler in a fresh process. Four balanced positions and predecessor order. Nine workloads with eight measured rounds, four additional workloads with four rounds under extra `-O2`. We checked objects, diagnostics, dependencies and return codes separately. No retained parser, PCH, object cache or executable link.

~~~sh
python3 -B test_profile.py
python3 -B verify_profile.py
~~~

## По-русски

**Заново собрали профиль выполнения после правки обхода дерева C++.** BOLT перестал видеть 13 устаревших записей. Само исправление профиля немного помогло, однако лучший прежний вариант всё равно оказался быстрее.

Знак минус в таблице означает ускорение. После повторного обучения обоих вариантов новый код экономит 0,35% по медиане и выигрывает 38 пар из 72. Если взять исходный код с прежним профилем, новая сборка проигрывает 1,02%. С дополнительным `-O2` она проиграла этой же исходной сборке все 16 пар. Поэтому по результатам опыта обычный ig++ не меняли.

Каждый раз запускали новый процесс компилятора. Драйвер, библиотеки и ассемблер одинаковые. Без PCH, кеша и линковки. Объекты, зависимости, сообщения компилятора и код выхода сверены отдельно. Обучали только горячие функции. Данные для обучения одинаковые.
