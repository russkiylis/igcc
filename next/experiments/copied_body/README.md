# A copy survives a changed function

**All eight forced-inline trials returned the old answer after the function changed.** A pointer still reached a separate, updated copy of the function. An earlier use in the caller had already been inlined. [По-русски](#по-русски)

The [previous guard](../constant_use/) excluded constexpr and immediate functions. This time the program calls `allowed(argc, argc)` at run time. Its separate body also has its address taken. Changing the comparison from `<=` to `<` should change the program's exit code from 27 to 13. A different object hash alone cannot show that the whole program is current.

| Function at `-O0 -g0` | With the constexpr check | With the [additional check](inline_body.py) |
|---|---|---|
| Ordinary function or plain `inline` | 8 correct | 8 correct |
| GNU `always_inline`, two spellings | 8 stale answers | 8 declined, regular compiler used |

The additional check excludes functions with `DECL_DISREGARD_INLINE_LIMITS` or the GCC `always_inline` attribute. The [runner](compare_inline.py) compiles both sources separately with ig++ exp2, runs the two programs and verifies the result after any refusal. Four modes from C++17 through C++26. These examples only cover the stated attributes and flags. The caller could contain other copies or folded values. No package uses this prototype.

~~~sh
python3 -B test_inline.py
python3 -B verify_inline.py
~~~

On Debian with the exp2 package and plugin development tools, use `python3 -B compare_inline.py new.json.gz --full` to run the [programs](inline_body.py) again.

## По-русски

**Во всех восьми случаях с принудительным встраиванием остался старый ответ.** Функция вызывалась во время работы программы. Был и указатель на неё. Компилятор успел встроить ещё одну копию в вызывающий код. При точечной пересборке отдельная функция поменялась, но программа вернула 27 вместо 13.

Дополнительная проверка исключила все восемь таких случаев. Полная компиляция дала ожидаемые 13. У обычных функций и простого `inline` все 16 объектов от двух вариантов алгоритма совпали с эталонами. Проверили четыре стандарта от C++17 до C++26 с `-O0 -g0`. Другие способы создания копий требуют отдельных проверок. Эксперимент в пакеты не входит.
