# Two edits, one C++ translation unit

**19.84 s → 14.04 s on Qt Creator's Lua `settings.cpp`** for changes to both a loop condition and a returned `TriState` value. The [earlier one-change implementation](../functions/) gave up halfway through and retried the whole compilation in 30.39 s total. We tested two ways to recover that time. The faster one skipped expansion and RTL generation for 29,805 of 30,706 functions. [По-русски](#по-русски)

| Method | Median elapsed (s) | What happens at the second edit |
|---|---:|---|
| Ordinary ig++ exp2 | 19.84 | Recompile normally |
| Single change | 30.39 | Discard partial assembly and start over |
| [Rollback](checkpoint.inc) | 19.95 | Resume the untouched compiler process |
| [Source ranges](ranges.py) and rollback | 14.04 | Compile through function 901 before allowing reuse |

GCC 16.2, amd64, one compilation at a time, `-O0 -g0`, original commands from [Qt Creator 16.0.1](../siblings/). No PCH, parser session, object cache or link. The times include the assembler. [One pilot](results/pilot.json.gz) followed by [four balanced rotations](results/full.json.gz) on the same file. The table uses the rotations only. The initial recording took 20.72 s versus 19.83 s for a regular compile. It stores 80,222,805 bytes of assembly and 54,989,734 bytes of checking data. The storage and first-build costs matter for a large project.

### What the compiler does

* Just before skipping the first function the plugin forks. The original waits. After an explicit refusal caused by a second GIMPLE difference it rewinds the shared assembly stream and continues from the first unprocessed function. A crash or unexpected diagnostic fails the experiment. The two compiler processes never run passes at the same time.
* To avoid this refusal, a second mode records the source ranges of 294 functions in the main input using `DECL_SOURCE_LOCATION` and `cfun->function_end_locus`. Line 403 is covered by six functions and line 512 by three. Compiling up to the last candidate covers both changed bodies (713 and 776), including surrounding lambdas. This is a scheduling hint. The previous checks on later functions still run, including GIMPLE, labels, declaration counters, exception summaries and stack alignment.
* The [runner](trial.py) checks the bytes between changes, the function identities and surrounding directives. A deliberate assembler error protects the incomplete stream. Each finished object, dependency file, diagnostic stream and return code is compared with an ordinary compilation. We also compare the complete assembly on the first rotation and on each subsequent single change. A branch edit and a string edit take the ordinary path. A later simple edit works again.

**Research only.** The file and four precise edits are controlled. GIMPLE dumps and these extra checks do not capture all effects of C++ changes, including diagnostics, global data and code outside function boundaries. No package uses this algorithm. Run `python3 -B test_checkpoint.py` and `python3 -B verify_checkpoint.py` here to check the recorded results.

## По-русски

**Две правки в тяжёлом файле Qt Creator заняли 14,04 с вместо 19,84 с у обычного ig++ exp2.** В `settings.cpp` изменили условие цикла в строке 403 и возвращаемое значение `TriState` в строке 512. [Прежний прототип](../functions/) умел заменить только одну функцию. При второй правке он выбрасывал уже сделанную работу и тратил в сумме 30,39 с.

Первый способ страховки — оставить исходный процесс GCC в точке, где собираемся впервые пропустить функцию. Дальше работает дочерний процесс. Если он находит второе отличие в GIMPLE, исходный процесс возвращает запись ассемблера к сохранённой позиции и заканчивает компиляцию. Медиана 19,95 с. В каждый момент работает один процесс. Авария или непредвиденное сообщение компилятора прекращают проверку.

Второй способ заранее учитывает обе правки. При первой компиляции записали диапазоны строк для 294 функций из основного файла. Из-за вложенных лямбд строка 403 входит сразу в шесть диапазонов, а 512 в три. Поэтому сгенерировали код до функции 901 включительно. Это покрывает обе изменившиеся функции под номерами 713 и 776. Для остальных 29 805 функций сохранили сверку GIMPLE, меток, номеров объявлений, свойств исключений и выравнивания стека. При совпадении пропустили преобразование в RTL и последующие проходы генерации кода.

В таблице медианы четырёх кругов с чередованием порядка. Один процесс компиляции, GCC 16.2, amd64, `-O0 -g0`, без PCH, живого парсера, кеша объектов и линковки. Ассемблер входит во время. Первоначальная запись стоила 20,72 с при обычной сборке за 19,83 с. Для одного исходника потребовалось около 135 МБ сохранённых данных. На тысячах файлов такой расход слишком велик.

Во всех парах сверены объектный файл, зависимости, сообщения и код возврата. В первом круге и на каждой последующей одиночной правке сверяли также весь ассемблер. Добавление ветвления и замена строки привели к полному проходу. Следующие простые правки снова ускорились. [Измерения](results/) и [проверки](verify_checkpoint.py) относятся только к этим изменениям. Для произвольного C++ они не исключают влияния на глобальные данные, предупреждения и код за границами функций. В пакет этот механизм не входит.
