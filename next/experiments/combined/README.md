# Reusing both sides of a C++ build

**19.81 s → 13.03 s for a specific pair of changes in Qt Creator's `settings.cpp`.** A saved parser and the [backend checkpoint](../checkpoint/) helped together. The initial build took 1.36 s longer than an ordinary compile with exp2. [По-русски](#по-русски)

| Method | Setup and first object, one run | Two changes, median of four runs |
|---|---:|---:|
| ig++ exp2 | 21.68 s | 19.81 s |
| Parsed headers | 22.06 s | 18.85 s |
| Backend checkpoint | 22.09 s | 14.07 s |
| Both | 23.05 s | 13.03 s |

We changed the loop condition on line 403 and the value returned on line 512 in one file. The combined approach retained a parser with 1,360,037 tokens, about 458 MiB resident. Each fresh child parsed the remainder. After checking source ranges and GCC's intermediate representation it could skip generating code for 29,805 functions. The [runner](run_combined.py) checked the assembly, object, dependencies and diagnostics against a regular compile. A change to the local control flow and one introducing new declarations each took the full path.

Single active compilation, x86-64, GCC 16.2, `-O0 -g0`, no PCH or object cache. Includes assembly. No final project link or program test. The [more aggressive experiment](../concurrent/) skips more work and needs additional checks. Neither approach is enabled in any package. Verify [these runs](results/) with `python3 -B test_combined.py` and `python3 -B verify_combined.py`.

## По-русски

**На двух правках в одном файле Qt Creator время сократилось с 19,81 до 13,03 с.** Подготовка и первый объект обошлись дороже на 1,36 с. В таблице выше приведён один запуск с нуля и медианы четырёх повторов после изменения.

Для `settings.cpp` оставили в памяти разобранные заголовки, около 458 МиБ. После правок в условии цикла и в возвращаемом значении дочерний процесс разбирал оставшуюся часть файла и проверял промежуточный код. Получилось пропустить генерацию кода 29 805 функций. При изменении структуры переходов или появлении новых объявлений проход завершался обычным способом.

Сверили ассемблерный текст, объектные файлы, зависимости и диагностику. Один поток, `-O0 -g0`, без PCH, кеша объектов и финальной линковки проекта. Это отдельный опыт на конкретных правках. В опубликованных пакетах такой пересборки пока нет.
