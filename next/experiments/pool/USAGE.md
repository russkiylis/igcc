# igcc-lab-pool

**Keep the parsers of several frequently edited C++ files in RAM, even when Ninja has only two jobs.** This optional command works with igcc-lab 0.5.1 lab5 and igcc 0.5.0 exp2 on Debian 13 amd64. It runs the unmodified lab5 compiler. [По-русски](#по-русски)

Start with a separate trusted project configured for `igcc-lab edit`. If the pool package is installed, run the following commands from the project directory. To use the source directly, replace `igcc-lab-pool` with `python3 -IB /path/to/pool.py`.

~~~sh
cmake -S . -B build-pool -G Ninja \
  -DCMAKE_C_COMPILER=/usr/bin/igcc -DCMAKE_CXX_COMPILER=/usr/bin/ig++ \
  -DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/igcc-lab-launch \
  -DCMAKE_EXPORT_COMPILE_COMMANDS=ON -DCMAKE_BUILD_TYPE=Debug \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON -DCMAKE_UNITY_BUILD=OFF
igcc-lab-plan build-pool --guards
igcc-lab-pool 2 build-pool -j2 --guards --overlap --check --report pool.json
~~~

The first number adds up to that many idle slots (0–8) **after the first build**. With `2` and `-j2`, up to four slots can retain parser state, plus a separate slot if you also set `--keep`. Ninja still runs at most two build jobs. The memory is allocated as slots are used. A parser can cost hundreds of MiB and can have a child process. Slot count is not a memory limit.

Save one change, press Enter, and repeat. Enter `q` to finish and write the local report. Close the session before changing the toolchain or build configuration. `--check` runs a second compilation to check the output and adds time. Keep it for validation. Remove it for measurements only on disposable builds. Compare the same edit order against `igcc-lab edit` or use zero extra slots. The report follows the lab5 format. Record the extra count alongside it.

No service or configuration is installed. Remove the extension with `sudo apt remove igcc-lab-pool`. To rebuild the package from the extracted source directory run `bash package out` as a regular user on Debian 13 amd64. Use a new output directory.

## По-русски

**Можно сохранить в памяти состояние разбора нескольких часто меняющихся файлов, даже если Ninja запускает всего две задачи одновременно.** Команда рассчитана на Debian 13 amd64 с igcc 0.5.0 exp2 и igcc-lab 0.5.1 lab5. Компилятор остаётся тем же.

Выполни команды выше в отдельном каталоге сборки доверенного проекта. Без установки пакета замени `igcc-lab-pool` на `python3 -IB /путь/к/pool.py`.

* Первое число задаёт от 0 до 8 дополнительных мест после первой сборки. Для `2` и `-j2` получаются четыре места. С ключом `--keep` для выбранного файла будет ещё одно отдельное место. Одновременно Ninja по-прежнему запускает до двух задач.
* Память расходуется по мере заполнения. Один парсер может занимать сотни МиБ и иметь дочерний процесс. Число мест не задаёт предел расхода памяти.
* Сохрани правку и нажми Enter в окне с командой. Повторяй после следующих правок. Введи `q`, чтобы закрыть сеанс и записать отчёт. Закрывай сеанс перед сменой компилятора и настроек сборки.
* Для первой проверки оставь `--check`. Он запускает независимую компиляцию и увеличивает время. Снимай его для замеров только в одноразовом каталоге. Сравни тот же порядок правок с `igcc-lab edit` или с нулём дополнительных мест. Формат отчёта такой же, как в lab5, поэтому число дополнительных мест запиши отдельно.

Пакет не устанавливает службы и настройки. Для удаления выполни `sudo apt remove igcc-lab-pool`. Для пересборки пакета из распакованных исходников запусти `bash package out` от обычного пользователя на Debian 13 amd64. Выбери новый каталог для результатов.
