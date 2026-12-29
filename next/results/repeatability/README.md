# How repeatable were the lab4 results?

**lab4 beat GCC 16.2 in 170 of 170 paired edits and ig++ exp2 in 159 of 170.** All eleven losses to exp2 were on the first edit in a session. [По-русски](#по-русски)

These are repetitions of 26 different edits across three workloads on one Ryzen 5 3600. The two sdktool and two Qt Quick rows repeat the same edits with different debug options. Every pair includes linking. One block pairs a run of each tool with the same edit sequence. Each tool took every position once. We compare the observed minimum and maximum ratios across blocks.

| Input | Blocks | Clean vs GCC | All edits vs GCC | Clean vs exp2 | All edits vs exp2 | Faster edits vs exp2 |
|---|---:|---:|---:|---:|---:|---:|
| sdktool `-O0 -g` | 4 | 2.165–2.176× | 2.657–2.658× | 1.424–1.425× | 1.786–1.788× | 44/48 |
| Qt Quick `-O0 -g` | 4 | 2.993–3.001× | 2.729–2.733× | 2.087–2.093× | 1.959–1.963× | 32/32 |
| sdktool `-O0 -g0` | 4 | 2.318–2.321× | 3.100–3.105× | 1.513–1.515× | 1.986–1.988× | 44/48 |
| Qt Quick `-O0 -g0` | 3 | 3.501–3.504× | 3.374–3.382× | 2.366–2.370× | 2.325–2.327× | 24/24 |
| QtConcurrent `-Og -g` | 3 | 1.313–1.314× | 2.194–2.197× | 0.918–0.919× | 1.532–1.535× | 15/18 |

Each ratio is reference time divided by lab4 time. Below 1× means slower. The edit series excludes the initial build and session shutdown. QtConcurrent starts more slowly than exp2. These short experiments cannot establish the effect on a full Qt tree or predict an arbitrary edit. The [8,691-compilation run](../qt6/) used exp2 alone for igcc.

[Setup and absolute times](../../debug/RESULTS.md) · [Raw reports](../../debug/results/)

## По-русски

**В 170 из 170 пар правки с lab4 были быстрее, чем с GCC 16.2. В 159 из 170 пар выиграли у ig++ exp2.** Все 11 проигрышей обычному ig++ пришлись на первую правку в сеансе.

Это повторные запуски 26 разных правок в трёх задачах на одном Ryzen 5 3600. Для sdktool и Qt Quick одни и те же правки повторили с отладочной информацией и без неё. Линковка входит в каждое время. В одном круге все компиляторы получают одинаковую серию правок. За все круги каждый побывал на каждой позиции по одному разу. В таблице минимум и максимум ускорения по кругам.

| Задача | Круги | С нуля к GCC | Серия правок к GCC | С нуля к exp2 | Серия правок к exp2 | Правок быстрее exp2 |
|---|---:|---:|---:|---:|---:|---:|
| sdktool `-O0 -g` | 4 | 2,165–2,176× | 2,657–2,658× | 1,424–1,425× | 1,786–1,788× | 44/48 |
| Qt Quick `-O0 -g` | 4 | 2,993–3,001× | 2,729–2,733× | 2,087–2,093× | 1,959–1,963× | 32/32 |
| sdktool `-O0 -g0` | 4 | 2,318–2,321× | 3,100–3,105× | 1,513–1,515× | 1,986–1,988× | 44/48 |
| Qt Quick `-O0 -g0` | 3 | 3,501–3,504× | 3,374–3,382× | 2,366–2,370× | 2,325–2,327× | 24/24 |
| QtConcurrent `-Og -g` | 3 | 1,313–1,314× | 2,194–2,197× | 0,918–0,919× | 1,532–1,535× | 15/18 |

Каждое ускорение равно времени сравниваемого компилятора, делённому на время lab4. Ниже 1× означает замедление. Серия правок исключает первую сборку и закрытие сеанса. На QtConcurrent чистая сборка медленнее exp2. По этим данным нельзя предсказать время любой правки или ускорение на всём Qt. В [полной сборке из 8 691 компиляции](../qt6/#по-русски) проверяли обычный exp2.

[Условия и время в секундах](../../debug/RESULTS.md#по-русски) · [Исходные измерения](../../debug/results/)
