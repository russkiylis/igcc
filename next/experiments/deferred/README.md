# Testing the same C++ declaration twice

**175,804 duplicate decisions, all with the same answer.** Avoiding the second call in one iteration made these three small timing tests 0.50–0.73% faster. Different linked compiler images can differ by that much for other reasons. This change remains experimental. [По-русски ↓](#по-русски)

At the end of a translation unit GCC can circle back through `deferred_fns`. Template instantiation, synthesized functions and new references can change the work list. [This trial](make_unit.py) changes only `c_parse_final_cleanups` in `gcc/cp/decl2.cc`, starting from the exp2 version with the visibility patch.

In a single iteration, `decl_needed_p` may be evaluated twice. The first evaluation requires `DECL_NOT_REALLY_EXTERN`. Therefore `DECL_REALLY_EXTERN` is false on this path, including after clearing `DECL_EXTERNAL`. The alias and COMDAT walks still run in order. We reuse the first answer **only if it was evaluated and only in this iteration**. A separate counter build always evaluates both when due, including negative decisions, and checks agreement.

| Test | Scope | Median control | Median paired change | Faster pairs |
|---|---|---:|---:|---:|
| 120 class template instantiations¹ | Object build | 435.45 ms | −0.50% | 7/8 |
| Qt Creator lexer | Object build | 664.43 ms | −0.52% | 8/8 |
| Qt Creator `messagemanager.cpp` | `-fsyntax-only` | 1,622.70 ms | −0.73% | 4/4 |

¹ Each type derives from two bases with virtual methods. A separate clone test covers a virtual base.

[Measurements](results/timing.json.gz) used one job on Debian 13 amd64, Ryzen 5 3600. Two distinct Clang 19 ThinLTO builds use the same profile without BOLT. After one warmup per variant, each four-pair block changes the order AB, BA, BA, AB. Timed object builds use `-c -o /dev/null`. Each change is the median of within-pair time ratios minus one. No linking or reuse of parsed headers.

Then 11 full object builds per engine compared control, modified, counting and released exp2 engines on identical paths. Objects, dependencies, diagnostics and statuses matched after removing just the counter line. There were 141,237 duplicates in `settings.cpp` and 27,308 in `messagemanager.cpp`. Across all inputs, 364 duplicate checks returned false. The downstream call to `expand_or_defer_fn` in this loop was never reached, so this suite provides no evidence for that path. Other cases include TLS, weak linkage, attributes, a missing inline definition, consteval, virtual bases and debug information. No general equivalence claim.

## Reproduce

From the repository root, the first two commands check the saved evidence. For a fresh trial use the prepared [native exp2 build tree](../../BUILD.md) in `WORK` with `src-igcc`, `native/optimized`, `native/compiler.profdata` and the matching installed compiler. Set `OUT` to a new path and `CREATOR` to the [pinned Qt Creator archive](../siblings/).

```sh
p=next/experiments/deferred
python3 -B "$p/test_deferred.py"
python3 -B "$p/verify_deferred.py"
python3 -B "$p/verify_deferred.py" --source "$WORK/src-igcc"
JOBS=2 bash "$p/build" "$WORK" "$OUT"
python3 -B "$p/measure.py" "$OUT" "$CREATOR" "$OUT/evidence.json.gz"
```

## По-русски

**GCC 175 804 раза повторил одну и ту же проверку и каждый раз получил тот же ответ.** Когда убрали второй вызов, разница в трёх замерах составила 0,50–0,73%. Для отдельно слинкованных компиляторов такая разница может возникнуть и из-за расположения кода. Эту правку в пакеты не включали.

В конце разбора файла GCC может несколько раз пройти список отложенных функций. Например, появилась новая инстанциация шаблона и стала нужна функция, которая раньше не использовалась. Поэтому результат нельзя без проверки переносить на следующий проход.

[Изменение](make_unit.py) затрагивает один оборот цикла в `c_parse_final_cleanups`. При первом вызове `decl_needed_p` уже установлен `DECL_NOT_REALLY_EXTERN`. Это означает, что `DECL_REALLY_EXTERN` ложен и останется ложным после снятия `DECL_EXTERNAL`. Все действия с псевдонимами и группами COMDAT сохранили в прежнем порядке. Повторно использовали ответ только в этой итерации и только если первый вызов действительно состоялся.

На Ryzen 5 3600 работал один процесс. Собрали два варианта на общем профиле ThinLTO до BOLT. Сначала прогрели каждый вариант, потом меняли порядок в четырёх парах по схеме AB, BA, BA, AB. Для 120 инстанциаций с двумя базовыми классами и виртуальными методами ускорение наблюдалось в семи парах из восьми. Для лексера Qt Creator все восемь пар дали небольшое улучшение. Для `messagemanager.cpp` во всех четырёх парах измеряли только разбор с `-fsyntax-only`. Полные результаты смотри в таблице выше.

После замеров проверили 11 входов на четырёх вариантах компилятора, включая отдельную сборку со счётчиками и выпущенный exp2. Сверили байты объектов, зависимости, сообщения и статусы. Убрали из диагностики только строку счётчика. В `settings.cpp` оказалось 141 237 повторов, в `messagemanager.cpp` ещё 27 308. По всему набору было 364 пары с отрицательным решением. Расхождений не нашли. Ни в одном примере именно этот цикл не вызвал `expand_or_defer_fn`, поэтому поведение этой ветки здесь не проверено. [Команды проверки](#reproduce)
