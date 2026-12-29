# Repeated walks through C++ class members

**A 64-entry table reduced median compilation time by 0.58% across the first four inputs and 0.65% across the next five.** It was faster in 71 of the 72 pairs. A larger table improved little on these examples. We found a reason to keep both versions out of the packages. [По-русски](#по-русски) · [Reports](results/)

GCC 16.2 asks `variably_modified_type_p` whether a type depends on a variable size. Following a linked list of members can mean visiting hundreds of methods to check a handful of data fields. In QtConcurrent the 4,096-slot index could skip 7,464,477 of 10,389,802 member visits. The full compilation finished 0.92% earlier. Only a small fraction of compilation time goes to this one walk.

| Input | Normal (ms) | 1 slot | 64 slots | 4,096 slots | Visits avoided with 4,096 |
|---|---:|---:|---:|---:|---:|
| sdktool addkit | 1346.2 | -0.36% | -0.59% | -0.65% | 61.1% |
| Qt Creator lexer | 664.5 | -0.09% | -0.09% | -0.08% | 32.2% |
| sdktool main | 1400.7 | -0.31% | -0.58% | -0.63% | 59.2% |
| QtConcurrent | 2029.6 | -0.55% | -0.81% | -0.92% | 71.8% |
| sdktool findkey | 1005.7 | -0.38% | -0.63% | -0.62% | 62.2% |
| sdktool get | 1031.3 | -0.32% | -0.52% | -0.59% | 60.1% |
| sdktool main (-g) | 1633.3 | -0.70% | -0.86% | -0.97% | 74.7% |
| Qt Creator messagemanager | 1750.9 | -0.36% | -0.70% | -0.78% | 64.4% |
| sdktool rmdevice | 1028.1 | -0.38% | -0.57% | -0.57% | 61.3% |

Eight balanced rounds after warmup per input on a shared Ryzen 5 3600. Each cell shows the median of paired changes in wall time. Lower is faster. The normal path preserves GCC's loop in the same experimental executable. The first four rows formed the initial group. Each run launched one compiler and produced an object and dependencies without a PCH or an object cache. These measurements exclude the link step.

### Why it stays experimental

[The index](index.inc) remembers a negative answer only for selected records with constant size and field offsets. The key includes the type's address, UID, first member and both size nodes. It stores integer addresses outside GCC's collector. A separate counter pass reruns the real checks even on a hit.

[The model test](exercise.cc) changes the offset of a field in place. The key is unchanged, so the fast path accepts a stale entry and the checking path deliberately rejects it. This demonstrates a limit of the key. We have no example of GCC producing that mutation in these programs. Shipping this would require proving when the list, its elements and referenced types can change, or limiting reuse to an interval where these mutations cannot happen.

The [compile-only sample](gxx_fields.py) has 210 GNU inputs and 18 local cases. All six paths agreed on exit status, objects and dependencies. 141 compiled and 87 were rejected. The checking path saw at least one hit in 77 files. Diagnostics were byte-identical in 224 cases. For the remaining four, all transcripts also appeared in repeated runs of exp2. [The harness](../gxx_cases.py) keeps the variants separate.

### Verification

```sh
python3 -B next/experiments/fields/test_fields.py
python3 -B next/experiments/fields/verify_fields.py
```

To repeat on Linux use an isolated [profiled compiler tree](../../BUILD.md), the exp2 release as control, the same [Qt Creator and QtConcurrent inputs](../seen/) and the GNU GCC 16.2.0 source archive. Use a fresh output directory. The experimental binary is separate from the installed tools.

```sh
cd next/experiments/fields
JOBS=2 bash build "$WORK" "$WORK/fields"
python3 -B time_fields.py "$WORK/fields/cxx" "$CREATOR" "$QT_TASK" basic.json.gz
python3 -B time_fields.py "$WORK/fields/cxx" "$CREATOR" "$QT_TASK" more.json.gz \
  --cases main-debug findkeyoperation getoperation rmdeviceoperation messagemanager
python3 -B gxx_fields.py "$GCC" "$WORK/fields/cxx" gnu.json.gz
python3 -B verify_fields.py --source "$WORK/src-igcc"
```

## По-русски

**Таблица на 64 записи сократила медианное время компиляции на 0,58% в первой группе и на 0,65% во второй.** Она выиграла 71 из 72 парных сравнений. Вариант на 4 096 записей сэкономил 0,63% и 0,67%. В пакет эти изменения не вошли.

В `gcc/tree.cc` функция `variably_modified_type_p` проверяет, может ли размер типа зависеть от переменной. Чтобы добраться до полей класса, GCC перебирает в том числе и методы. В QtConcurrent можно было пропустить 7,46 млн из 10,39 млн шагов по этому списку. Компиляция целого файла ускорилась на 0,92%. Доля времени в этой функции невелика.

В таблице выше по восемь пар на каждый вход. После прогрева меняли порядок четырёх режимов внутри одного исполняемого файла. Считали медиану относительного изменения времени до получения объекта и файла зависимостей. Первые четыре строки относятся к исходной группе, остальные пять к дополнительной. Линковка приложения в замер не входила.

[Модель на C++](exercise.cc) показывает риск. Мы меняем смещение поля прямо в существующем узле. Адрес и номер типа, начало списка и размеры в ключе остаются прежними. Быстрый режим принимает старую запись, контрольный ловит несоответствие. Такую мутацию мы специально создали в модели. В проверенных сборках GCC её не наблюдали. До включения в пакет нужно доказать, когда список, его элементы и вложенные типы уже точно не изменятся.

Из 210 примеров GNU и 18 наших проверок компиляция прошла в 141 случае, ещё 87 получили ожидаемые ошибки. В 77 файлах были попадания в таблицу. В шести режимах совпали коды завершения, объекты и зависимости. В 224 случаях сообщения совпали побайтно. В оставшихся четырёх все варианты порядка сообщений встречались и в повторных запусках обычного exp2.
