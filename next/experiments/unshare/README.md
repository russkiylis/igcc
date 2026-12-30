# GNU 16.2 unshare_expr

The experiment changes one root check in gcc/gimplify.cc. Only the leaf
variant skips the generic tree walker. Both private links reuse the original
objects and compiler profile. No PCH or compiler result cache is involved.

## Source argument

For unshare_expr at gcc/gimplify.cc:1096 the visitor receives null data and
the walk uses no visited set. At gcc/tree.cc:11719 the walk returns directly
on null, otherwise calls mostly_copy_tree_r. For tcc_type, tcc_declaration
and tcc_constant this visitor sets walk_subtrees to zero, leaves the root
unchanged and returns null. The only sibling walks still permitted at that
point are TREE_LIST and OMP_CLAUSE. Both have class tcc_exceptional in
gcc/tree.def. A language hook runs only after these early exits.

The guard matches those exact classes. It does not strip location wrappers.
SAVE_EXPR, TARGET_EXPR, BIND_EXPR, statement lists, deep unsharing,
copy_if_shared_r and unshare_expr_without_location keep their existing paths.
generate.py checks four source hashes and can produce a context diff.

## Run on Debian 13 x86-64

Use the owner of the native GCC build and fresh private output paths. Keep
../backend.mk and ../exprstack/compare.py available. The two builds need
Clang, LLD and llvm-ar 19, the installed igcc 16 toolchain, /work/src-igcc,
the existing /work/native/optimized/gcc tree and /work/native/compiler.profdata.
Each gets a separate ThinLTO cache and a copy of libbackend.a.
QMLCOMM points to the Qt Creator qmlcomm source directory.

~~~sh
./build /work /work/unshare0 base
./build /work /work/unshare1 leaf
a=/work/unshare0/cc1plus
b=/work/unshare1/cc1plus
python3 -B bounds.py "$a" "$b" /work/unshare-bounds.json
python3 -B ../exprstack/compare.py "$a" "$b" /work/unshare-run   --source "$QMLCOMM" --private /work/qthdr1/root --rounds 12 --cases state image instance
python3 -B verify.py /work/unshare-run/report.json --bounds /work/unshare-bounds.json
python3 -B generate.py /work/src-igcc /work/unshare.diff --diff
~~~

The shared runner names the second binary stack. Here that field always refers
to unshare1/cc1plus. Keep binary.sha256 for both builds. The runner checks
diagnostics, assembly and dependencies before storing each time pair.
verify.py checks archived inputs, report structure and ratios. Saved digests
alone cannot prove which change a remote binary contains.

## Что показал профиль

В профиле Qt для игцц exp2 на x86-64 из 19 745 наблюдений 12 приходятся на
copy_if_shared_r и 37 на mostly_copy_tree_r. Проверен именно образ cc1plus
с SHA-256 ab9964d15bd4456932677cda84ece4db71acb7e898d151610fdbc2aab0d1413c.
Адреса относятся к этому образу с BOLT. Экспорт copy_if_shared в 0x397ad30
передаёт обработчик 0x44034c4. Тот загружает класс узла в 0x44034d1 до теста
TREE_VISITED. В unshare_expr переход через walk_tree_1 и обработчик 0x440251a
сохранился и для тех корней, на которых обход немедленно завершается.

На Mac arm64 с целью x86-64 Linux измерены **количества вызовов** в отдельной
инструментированной сборке. У режима leaf счётчиков нет.

| Файл | Входы в unshare_expr | Корни трёх классов | Доля |
|---|---:|---:|---:|
| changestatecommand.cpp | 129789 | 96252 | 74,16% |
| imagecontainer.cpp | 163321 | 110072 | 67,40% |
| instancecontainer.cpp | 137727 | 97340 | 70,68% |
| Всего | 430837 | 303664 | 70,48% |

На тех же файлах у copy_if_shared_r было 12 688 первых посещений из 14 933.
Из 716 завершённых контекстов ни один не создал таблицу формальных временных
переменных. Поэтому в пробную сборку вошёл только ранний выход из unshare_expr.
В оставшихся случаях он добавляет проверку класса до обычного обхода. Замер
времени нужен отдельно.

[Счётчики](results/mac-counts.json) содержат результаты отдельной сборки
counter.py и хеши продуктов после удаления диагностических строк COUNT и TABLE.
Счётчик unshare_leaf учитывает только ненулевые корни трёх классов.
Поля с суффиксом expr считают все остальные классы. Для воспроизведения
counter.py SOURCE OUTPUT выводит порядок полей COUNT и создаёт инструментированный
gimplify.cc. TABLE сообщает занятость и вместимость при освобождении таблицы.

Кандидат и исходный компилятор дали побайтно одинаковые ассемблер, диагностику
и зависимости на трёх файлах Qt. [Проверки границ](results/mac-bounds.json)
сравнивают stderr, GIMPLE и ассемблер при -O0 и -O2 с -g и -fchecking=2 в одном
каталоге на пару. Тесты охватывают VLA, OpenMP, исключения, временные объекты,
указатели на члены класса и выражения GNU. При смене каталога отладочные пути
могут менять ассемблер. Для проверки сохранённых результатов достаточно
запустить python3 -B verify.py.

## Native result on Debian x86-64

A Ryzen 5 3600 ran both ThinLTO builds with the same profile. The early
return lost all **36 of 36 Qt wall-time comparisons**. Median candidate
time divided by control time was 1.00504 (CPU 1.00467). The atoms case
regressed to 1.01534 and the chains case improved to 0.98507. Each input
used 12 alternating pairs after warm-up. All 18 additional GIMPLE, assembly
and diagnostic comparisons agreed. Detailed measurements remain on the
host. A high number of eligible calls did not translate to faster Qt
compilation. This experiment is excluded from the released frontend.

На Ryzen 5 3600 обе сборки ThinLTO использовали один профиль. Ранний
возврат проиграл по времени во всех 36 парах на Qt. Медианное отношение
времени опыта к контролю составило 1,00504, по процессорному времени
1,00467. На одиночных выражениях получили 1,01534, на цепочках 0,98507.
На каждый вход пришлось 12 пар с чередованием порядка после прогрева.
Во всех 18 дополнительных сравнениях совпали GIMPLE, ассемблер и
диагностика. Исходные измерения остались на стенде. Большое число
подходящих вызовов не привело к ускорению Qt. В релиз правка не вошла.
