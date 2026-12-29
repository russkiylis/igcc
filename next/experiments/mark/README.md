# Do repeated GCC mark operations warrant a second index?

**No gain on either tested source.** A table of recent pointers found 59–66% of calls to `ggc_set_mark` while tracing roots. Even with 25 million hits on a single compilation, it failed to pay for itself. This experiment stays out of the packages.

| Source | Calls in check run | Table entries | Hits | Median wall change | GC time in separate probe |
|---|---:|---:|---:|---:|---:|
| action.cpp | 12,618,735 | Off | — | Baseline | 248 ms |
| | | 1,024 | 7,537,457 | +0.04% | 254 ms |
| | | 8,192 | 8,056,136 | −0.01% | 250 ms |
| | | 65,536 | 8,326,585 | −0.01% | 252 ms |
| utils.cpp | 39,047,235 | Off | — | Baseline | 764 ms |
| | | 1,024 | 23,137,036 | +0.23% | 782 ms |
| | | 8,192 | 24,717,901 | +0.13% | 772 ms |
| | | 65,536 | 25,485,578 | +0.26% | 779 ms |

### Implementation and limits

[The experiment](table.inc) runs only after clearing the authoritative marks, during `ggc_mark_roots` and before finalizers. Matching a complete non-null address in the current collection allows an immediate positive answer. A collision always goes through the normal bitmap lookup. At the next collection the table starts empty. In verification mode every hit independently checks the real bitmap using `ggc_marked_p`. This depends on the existing mark traversal and on marks staying set during that phase. It should not be generalized to other phases.

The comparison uses one GCC 16.2 executable built with PGO and ThinLTO, before BOLT. Even the off path includes the new branch. Each configuration takes each of the four positions once per source. The numbers are median changes relative to off in the same round. Instrumented collection intervals and hit counts come from additional compilations after timing. Address placement can change the number of collisions. No uninstrumented reference is needed to reject this candidate, and no claim of equivalence to an unmodified compiler's speed is implied.

The [raw results](results/first.json.gz) include object, dependency, return status and diagnostic checks against exp2. The two sources are Lua plugin bindings from Qt Creator 16.0.1 that triggered one and two collections in the [previous experiment](../heap/). The probe, all 32 timed compilations and the independent bitmap checks agreed with the reference.

```sh
cd next/experiments/mark
python3 -B test_mark.py
python3 -B verify_mark.py
# In the private exp2 build tree, with an unused output path
bash build "$work" "$work/mark"
python3 -B timing.py "$creator" "$work/mark/cxx" new.json.gz --cases action utils --rounds 4
python3 -B verify_mark.py --source "$work/src-igcc/gcc/ggc-page.cc"
```

## По-русски

В GCC для каждой страницы памяти есть карта живых объектов. При обходе корней сборщик мусора встречает одни и те же адреса миллионы раз. Я добавил небольшую таблицу недавно отмеченных адресов. Совпадение полного адреса позволяет пропустить поиск страницы и проверку бита. В отдельном проверочном режиме каждое совпадение перепроверяется по исходной карте.

На `utils.cpp` самая большая таблица узнала 25,5 млн адресов из 39 млн обращений. При этом компиляция заняла на 0,26% больше времени. На `action.cpp` разница оказалась близка к нулю. Само обращение к дополнительной таблице и запись при промахе тоже требуют работы. Раздельно их стоимость не измерялась. В пакет этот код не входит.
