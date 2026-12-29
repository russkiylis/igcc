# A changed function can leave a stale caller

**The unguarded prototype returned 27 when an ordinary compilation returned 13.** All eight cases with compile-time evaluation failed across C++17, C++20, C++23 and C++26. The [extra check](case.py) rejected those eight partial rebuilds. Ordinary compilation in the fallback path gave 13 in every case. [По-русски](#по-русски)

The [original experiment](../splice/) changes a loop comparison in one function and lets GCC generate the changed machine code. The following input tests a separate effect on the caller.

```cpp
constexpr int limit(int value) { return value; }

constexpr int allowed(int left, int right) {
    int count = 0;
    for (int i = left; i <= limit(right); ++i)
        ++count;
    return count;
}

int main(int argc, char **) {
    constexpr int selected = allowed(5, 5) ? 27 : 13;
    return allowed(argc, argc + 1) ? selected : 1;
}
```

Replace `<=` with `<`. Both versions still enter the loop for the call with `argc`. For `allowed(5, 5)` the original loop runs once and the edited loop never runs. The compiler evaluates that call before generating code for `main`. Replacing the body of `allowed` alone leaves the original 27 in the caller.

We also tested the same algorithm in a lambda whose call operator becomes implicitly `constexpr`. GCC sets the flag before invoking `PLUGIN_PRE_GENERICIZE` in `gcc/cp/decl.cc`. The [protected variant](case.py) checks `DECL_DECLARED_CONSTEXPR_P` and `DECL_IMMEDIATE_FUNCTION_P` there, before indexing any expression in the function. It excludes even an eligible function with no demonstrated constant use. This conservative check addresses this particular failure. Other ways to affect callers still require investigation.

| Kind of function | Ordinary result after edit | Original trial | With the extra check |
|---|---:|---:|---:|
| Regular call and regular local initialization | 13 | 13 | 13 |
| Explicit constexpr | 13 | 27 | Refused, full compile → 13 |
| Implicit constexpr call operator | 13 | 27 | Refused, full compile → 13 |

Each row was checked at `-O0 -g0` in four language modes with ig++ exp2 based on GCC 16.2. Both variants matched the eight ordinary cases. The [runner](try_use.py) compiles, links and runs only these self-contained examples. The wrong result is retained as test evidence. No package contains either prototype. Run `python3 -B test_use.py` for the portable C++17 inputs and `python3 -B verify_use.py` to check the [archived trials](results/).

## По-русски

**Обновили тело функции и получили 27 вместо 13.** Это реальная ошибка первого прототипа. В примере выше меняем только знак `<=` на `<`. Для `allowed(argc, argc + 1)` цикл по-прежнему выполняется. А для `allowed(5, 5)` раньше выполнялся один раз, теперь ни разу. Результат второго вызова компилятор успел вычислить и записать в `main`. Если заменить только тело `allowed`, в вызывающей функции останется старое число.

Проверили три варианта программы. В первом оба вызова обычные. Во втором функция объявлена `constexpr`. В третьем это лямбда, у которой сам компилятор признаёт оператор вызова пригодным для вычисления при компиляции. Поиск ключевого слова в теле функции такую зависимость не обнаружит.

В `gcc/cp/decl.cc` к моменту вызова `PLUGIN_PRE_GENERICIZE` GCC уже принял решение о лямбде. [Новая проверка](case.py) смотрит на `DECL_DECLARED_CONSTEXPR_P` и `DECL_IMMEDIATE_FUNCTION_P` до регистрации выражений. Для таких функций отказываемся от точечной пересборки, даже если использование при компиляции не доказано.

На C++17, C++20, C++23 и C++26 без проверки получили восемь неверных результатов. С проверкой во всех восьми случаях сработал отказ и полная сборка вернула 13. Восемь обычных вариантов, по четыре с проверкой и без неё, дали правильные объекты и результат. Сборки выполнялись при `-O0 -g0` на базе GCC 16.2. Эта проверка закрывает один конкретный риск. Применять прототип на произвольном проекте пока нельзя.

[Программы и условия](case.py) · [Запуск](try_use.py) · [Результаты](results/) · [Опыт с тяжёлым файлом Qt Creator](../splice/#по-русски)
