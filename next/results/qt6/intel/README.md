# QtCore 6.8.2 · Intel Core i3 M 380

**62.45 seconds saved in one clean build.** This historical run used exp1 on a CPU without AVX. Its linker settings broke C++ exception handling. We extracted the exp2 package on Intel and checked its [link settings](../../../PORTING.md) separately. The [executable and shared-library tests](../../../tests/unwind) passed with the default linker and mold. The [standard library throw test](../../../tests/unwind-stl) passed in C++98, 11, 14, 17, 20, 23 and 26 modes. The complete exp2 run is on [Ryzen](../). Both GNU drivers built 358 objects from the same normalized commands. The normalized compiler warning lines matched including multiplicities.

![QtCore build time on a Core i3](qt-en.svg)

| Compiler, one run each | Wall time | User + system CPU time | Peak RSS reported by GNU time |
|---|---:|---:|---:|
| [Debian GCC 16.2.0](real-gcc-summary.json) | 492.62 s | 1,830.29 s | 495.9 MiB |
| [igcc 0.5.0~exp1](real-igcc-summary.json) | 430.17 s | 1,585.86 s | 492.2 MiB |
| [Clang 23.1.8](real-clang-summary.json) | 690.48 s | 2,555.78 s | 270.2 MiB |

**Scope.** Debian 13 amd64, two cores, four threads, Ninja `-j4 Core`, Debug, mold 3.0.0 and a shared libstdc++. No PCH, unity or ccache. Qt configured 8,697 compilation commands on this machine. Only 55 C and 303 C++ objects ran for the Core target. The GNU plans mainly use `-Og`. Qt left optimization at the compiler default in the corresponding Clang plan. Configuration was outside the clock. The Clang run was recorded separately on the same sources. In the final GNU pair igcc ran first. CPU seconds accumulate across jobs. The RSS column does not measure simultaneous memory use of the build.

**What changed.** [Ninja intervals](intervals.json.gz) were shorter for 321 of 358 object jobs. Median job duration fell from 5.198 to 4.547 seconds. For the same 100 longest Debian object jobs, summed duration fell from 854.265 to 726.158 seconds. Jobs overlap, their sum can exceed the elapsed time. Selecting the slowest jobs in the baseline can exaggerate improvement in that subset.

**Correctness checks.** The [warning comparison](warnings.json) found 378 warning lines with five distinct texts in both GNU builds, including 377 instances of `-Wsfinae-incomplete=`. We normalize the build directory and compare multisets of lines containing `warning:`. Notes and carets are outside this comparison.

[QtCore audit](real-core.json) found the same 7,222 exported symbol records under the tested criteria. None of the 358 object files were byte-identical to the Debian build. Removing `.comment` with objcopy made 268 match. Another 80 matched in `objdump -drw`. Ten disassemblies differed. Matching symbol names and selected metadata cannot establish full ABI or runtime compatibility.

[Independent replay](reference.json) then replaced the C and C++ front ends with the original GNU 16.2 binaries in the same igcc tree. Keeping the driver, headers and generated files fixed, **all 358 objects matched byte for byte**. This isolates the front-end changes for these commands. It does not identify the cause of each difference from Debian or test the rest of Qt.

[Reproduction commands](../REPRODUCE.md) · [Package identity](../../validation/amd64/build-info) · [Linker results](../../link-intel.json)

## По-русски

Замер относится к exp1. В нём обнаружили ошибку компоновки, из-за которой программа могла аварийно завершиться при обработке исключения. На Intel распаковали готовый пакет exp2. [Проверка исключений](../../../tests/unwind) прошла внутри программы и через общую библиотеку с системным линковщиком и mold. [Перехват исключения из `std::vector::at`](../../../tests/unwind-stl) прошёл в режимах C++98, 11, 14, 17, 20, 23 и 26. Полный прогон exp2 выполнен на [Ryzen](../#по-русски).

**На старом двухъядерном Intel без AVX выиграли 62,45 с, или 12,68% времени одной чистой сборки QtCore.** В конфигурации Qt есть 8 697 команд, но для цели Core выполнились только 358 компиляций. Полный Qt по этой цифре оценивать нельзя.

![Время сборки QtCore на Core i3](qt-ru.svg)

Обе GNU-сборки использовали одинаковые команды после замены путей. На 321 объекте из 358 время задачи уменьшилось. Медиана снизилась с 5,198 до 4,547 с. Пиковый RSS отдельного процесса по GNU time остался близким. У Clang он заметно меньше. Qt выбрал разные настройки оптимизации для GNU и Clang.

У GCC и igcc совпали списки предупреждений и все 7 222 проверенные записи экспортируемых символов. При сравнении с Debian у десяти объектов различался дизассемблированный код. После подстановки исходных программ GNU GCC 16.2 при тех же заголовках и драйвере, что у igcc, все 358 объектов совпали побайтно. Это проверка конкретных файлов. Поведение приложения и совместимость всех библиотек требуют отдельных тестов.

### Маленькая пересборка с кешем

[Отдельный тест Qt 5.15 с Eigen и QCustomPlot](../../mold-intel.json) на том же Intel. Два прохода в обратном порядке, Debug, C++20, Ninja `-j3`, mold 3.0.0. В строке Debian с ccache сборочная система запускает кеш явно. У igcc включены автоматические ccache и `-pipe`. Сравнение этих строк охватывает поведение драйвера целиком. Установка каждого компилятора и CMake в измерение не входят.

| Медиана, с | С нуля | Новая правка | Откат | Общий заголовок | Повтор из кеша |
| --- | ---: | ---: | ---: | ---: | ---: |
| Debian G++ 16.2.0 | 71,853 | 9,090 | 9,098 | 68,565 | 71,610 |
| Debian G++ 16.2.0 + ccache | 72,595 | 9,174 | 0,177 | 69,058 | 0,443 |
| igcc 0.5.0~exp1 + auto | 65,528 | 8,067 | 0,178 | 60,841 | 0,444 |
| Сокращение времени, % | 9,7 | 12,1 | -1,0 | 11,9 | -0,2 |

Последняя строка сравнивает igcc со второй строкой таблицы. При возврате к известному состоянию разница по медианам меньше двух миллисекунд. При новой правке igcc сохранил преимущество, но до пятикратного ускорения здесь далеко.
