# Qt feature reads in one libcpp pass

## English

This private Mac experiment links a separate GCC 16.2 cross frontend. It
collects feature dependencies in an ordinary C++ compilation. No auxiliary
`-E` process is needed for the decision. A second, independent compiler checks
every version. No normal build receives an output.

* `generate.py` extends a generated copy of the regions experiment. The hook
  in `_cpp_notify_macro_use` sees the first expansion or definedness test,
  including pasted tokens and `defined`. It leaves GCC's flags and callbacks
  alone. Additional hooks mark definition attempts, undefinition, push, pop
  and poison. The log contains only `QT_FEATURE_` names and physical identity.
* `d` records a definition attempt, `u` a first use, `n` a test while
  undefined, `x` a state change. A clean compilation, exactly one `d` in
  the selected physical header, a single visit, no other events for the key,
  strict command and sign-change checks from [features](../features/README.md)
  and a fresh check of all positive and negative inputs are required.
  The log counts first uses per definition, not every expansion.
* `small.json` covers 20 C++ cases. Four unused edits passed. The filter
  refused a pasted read, ordinary reads, tests, repeated definitions,
  undefinition, stack operations, verbose debug information and a previously
  absent file queried by `__has_include`. The latter changed the event
  sequence from `d` to `du`. Trace-disabled builds also matched the originals.
* `real.json` matches the earlier sets from `-dM`, `-dU` and `-dD` for all
  four original Qt Creator units. Of 332 visible unit/feature pairs, 36 were
  observed and 263 had only a single definition. These counts are screening
  evidence. Four selected features were actually switched one by one on each
  unit. Twelve decisions passed and exactly matched fresh compilations.
  ImageContainer gave `ddu` for all four. Two edits caused errors, one changed
  assembly and one was harmless. All sixteen dependency files stayed equal.

## Русский

Отдельно собранный на Mac кросс-компилятор GCC 16.2 регистрирует зависимости
от макросов за одну обычную компиляцию C++. Для решения не требуется запуск
`-E`. Каждую версию дополнительно проверяет независимый компилятор. Эксперимент
не подключается к обычным сборкам.

* Генератор расширяет временную копию regions. Вызов внутри
  `_cpp_notify_macro_use` видит первую подстановку или проверку существования,
  включая `##` и `defined`. Он сохраняет флаги и обработчики GCC. Отдельно
  фиксируются определения, отмены, стек макросов и запрет имени.
* `d` означает попытку определения, `u` первое обращение, `n` проверку
  неопределённого имени, `x` изменение состояния. Требуются чистая сборка,
  один вход в выбранный заголовок, единственная запись `d` из этого файла
  для нужного имени, ограничения [features](../features/README.md) на команду
  и смену знака, свежая проверка зависимостей и отсутствовавших файлов.
* Из 20 небольших примеров в `small.json` разрешены четыре безвредные правки.
  Появление файла для `__has_include` изменило события с `d` на `du`.
  Прототип отклонил этот случай, `-g3`, повторное определение, чтения,
  включая склейку, проверки существования, отмену и операции со стеком.
* На четырёх файлах Qt Creator совпали множества видимых, прочитанных и
  повторно определённых имён из прежних запусков `-dM`, `-dU` и `-dD`.
  Из 332 видимых пар «файл и флаг» 36 прочитаны, у 263 есть только одно
  определение. Реально проверены 16 правок четырёх флагов. Все 12 разрешений
  совпали со свежей сборкой. У ImageContainer четыре отказа с `ddu`.
  Две правки вызвали ошибки, одна изменила ассемблер, одна была безвредна.
  Зависимости во всех 16 случаях остались прежними.

## Serial edit / Последовательная правка

`edit.py` switches `QT_FEATURE_permissions` from 1 to −1 and back in a
private copy of Qt 6.8.2. Only the preceding generation is available in each
pass. Each initial index is populated from a fresh traced compile and checked
separately. The second pass reverses both the unit order and which side runs
first. Timers use monotonic wall time. Lookup includes the in-memory action
index and input checks. Restore includes reading, hashing and writing the
assembly and dependency files. A miss includes compilation, trace processing
and index replacement. Setup, initial fill, independent controls of the initial
fill and comparison of results are outside the edit total. The four fresh
compiles of the changed version are timed separately. All compiles must
succeed silently and file contents must match exactly.

`edit.py` меняет `QT_FEATURE_permissions` с 1 на −1 и обратно во временной
копии Qt 6.8.2. Каждый проход видит только предыдущую версию, для неё заново
строится и проверяется индекс. Во втором проходе перевёрнуты порядок файлов
и очередность контроля и опыта. Время измерено монотонными часами. Поиск
включает обращение к индексу в памяти и проверку входов. Возврат включает
чтение, сверку хешей и запись ассемблера и зависимостей. При промахе учтены
компиляция, обработка трассы и обновление индекса. Подготовка, первоначальное
заполнение и его контроль, сравнение результатов исключены из суммы правки.
Четыре свежие компиляции изменённой версии измерены отдельно. Обязательны
успешный статус, пустая диагностика и точное совпадение файлов.

| permissions | Lookup, s | Restore, s | Rebuild, s | Update, s | Edit total, s | Fresh four, s |
|---|---:|---:|---:|---:|---:|---:|
| 1 → −1, fresh first | 0.1291 | 0.0048 | 1.3612 | 0.0518 | 1.5469 | 4.8457 |
| −1 → 1, trial first | 0.1100 | 0.0043 | 1.3124 | 0.0496 | 1.4763 | 4.9543 |
| Both passes | 0.2391 | 0.0091 | 2.6736 | 0.1014 | 3.0233 | 9.8000 |

Six restored pairs matched exactly. Only ImageContainer needed recompiling
in each pass. Each separate initial fill took 4.772 s and 5.058 s respectively.
All totals were calculated before rounding.

За два прохода шесть пар файлов вернулись без отличий. Оба раза пересобрался
только ImageContainer. На первоначальное заполнение в каждом проходе ушло
соответственно 4,772 и 5,058 с сверх времени правки. Суммы посчитаны до округления.

Two passes on fixed inputs do not characterize project performance. This
tests assembly output from a Mac cross frontend on one header and four units.
The experiment assumes a frozen input tree and does not check linking, ABI
compatibility, modules, PCH or concurrent edits.

Два прохода на одном заголовке и четырёх файлах не определяют скорость
проекта. Здесь проверен ассемблер кросс-компилятора на Mac. Дерево входов
во время каждого запуска считается неизменным. Линковка, ABI, модули,
PCH и конкурентные изменения не проверялись.

## Commands / Команды

From the repository root with Python 3.11+. This test is offline.
Из корня проекта с Python 3.11+. Проверка работает без компилятора.

```sh
f=next/experiments/regions/featuretrace
python3 -B -Werror "$f/test_featuretrace.py"
```

Use the variables from [the Mac cross build](../README.md#reproduce).
That build produces the ordinary frontend in `obj/gcc` and the original
regions probe in `trace`. The feature experiment requires an additional
relink into a new directory outside `NEW_CROSS_DIR`. Set `NEW_FEATURE_DIR`
to that new absolute path. Start with the small cases.

Задай пути из [инструкции для Mac](../README.md#reproduce). В готовом дереве
`obj/gcc` содержит обычный фронтенд, а `trace` исходный опыт regions. Для
регистрации макросов собери отдельный фронтенд. В `NEW_FEATURE_DIR` укажи
абсолютный путь к новому каталогу вне `NEW_CROSS_DIR`. Начни с малых примеров.

```sh
bash "$f/build" "$NEW_CROSS_DIR" "$NEW_FEATURE_DIR"
a="$NEW_CROSS_DIR/obj/gcc/cc1plus"
x="$NEW_FEATURE_DIR/cc1plus"
python3 -B -Werror "$f/small.py" "$a" "$x" "$NEW_FEATURE_DIR/small.json"
python3 -B -Werror "$f/real.py" "$a" "$x" "$SYSROOT" "$QMLCOMM" "$NEW_FEATURE_DIR/real.json"
```

The recorded Qt comparison requires the original reference image hash.
The build check and timing require both recorded image hashes. Relinking
can change them. Run timing separately from other workloads and use a
fresh output path.

Для сравнения на Qt требуется совпадение хеша контрольного компилятора.
Проверка сборки и замер требуют совпадения хешей обоих бинарников с отчётом.
При повторной линковке они могут измениться. Замер запускай отдельно от
других нагрузок с новым путём результата.

```sh
python3 -B -Werror "$f/test_featuretrace.py" --build "$NEW_CROSS_DIR" "$NEW_FEATURE_DIR"
python3 -B -Werror "$f/edit.py" "$a" "$x" "$SYSROOT" "$QMLCOMM" "$NEW_FEATURE_DIR/edit.json"
```
