# Linked trials / Методика

`total_ns = setup_lookup_ns + compile_restore_ns + archive_ns + link_ns`

## English

Each pair compares a fresh GCC build of all 47 units with a batch restoring
41 and recompiling six. Both create a fresh GNU ar archive and link every
member with mold and the same probe. The first scenario switches
`QT_FEATURE_datestring` from 1 to −1. The second repeats that switch in a
private copy and changes `InputEventCommand`, already one of the six misses.
The probe count must move from 1 to 7. Relative to the header edit alone,
only that object changes and all depfiles stay identical.

Serial wall time includes batch setup, disk lookup and input checks, output
writes, compilation, recording misses, archiving and linking. It excludes
initial cache fill, edits, probe compilation, the preliminary count-1 run,
output comparisons, execution and reporting. The checker takes the median
of paired GCC/batch totals. A lone C++ edit can require just one compilation.
Parallel scheduling and contention under `-j12` were never measured.

**Freeze all inputs externally.** Keep files, missing paths, links, tools,
permissions and mounts stable between the scripted edits. Stop generators
and competing writers. `--frozen` asserts this condition without locking.

## Русский

В каждой паре GCC заново собирает все 47 единиц, опыт возвращает 41
и пересобирает шесть. Обе стороны создают архив GNU ar и через mold
линкуют все его члены с одной проверочной программой. Первый сценарий
меняет `QT_FEATURE_datestring` с 1 на −1. Второй повторяет это в отдельной
копии и меняет `InputEventCommand`, уже попавший в шесть пересборок.
Счётчик должен измениться с 1 на 7. Относительно первой правки меняется
только один объект, все файлы зависимостей сохраняются.

Таймер включает подготовку группы, поиск и проверку входов, возврат файлов,
компиляцию, запись при промахах, архивацию и линковку. За его пределами
остаются начальное заполнение, правки, сборка проверочной программы,
предварительный прогон со значением 1, сверка результатов, выполнение
и отчёт. Множитель — медиана отношений времени GCC к времени опыта
внутри пар. Для отдельной правки C++ может хватить одной компиляции.
Распределение задач и конкуренция за ресурсы при `-j12` не измерялись.

**Обеспечь неизменность входов между правками скрипта.** Зафиксируй файлы,
отсутствующие пути, ссылки, инструменты, права и точки монтирования. Останови
генераторы и параллельную запись. `--frozen` не блокирует файлы.

## Reproduce / Повторить

Bash, Python 3.11+, Debian x86-64, [GCC 16.2 drivers](../featurelinux/README.md)
(`control`, `trace`), Qt 6.8.2 Core/Gui, moc, GNU ar, mold. From the repository
root / Из корня репозитория. `QMLCOMM` = original QmlPuppetCommunication
directory without symlinks / исходники без симлинков. `PRIVATE` = Qt private
package root / корень приватных заголовков Qt (`/` if installed / если
установлены). `RESULTS` = existing private directory outside sources /
существующий приватный каталог вне исходников.

```bash
set -euo pipefail
e=next/experiments/regions
f="$e/featurelink"
out=$(mktemp -d "$RESULTS/featurelink.XXXXXXXX")
py=(python3 -B -Werror)
inputs=("$control" "$trace/cxx" "$QMLCOMM")
opts=(--private "$PRIVATE" --autogen "$out/moc" --frozen)
bash "$e/featurewide/autogen" "$QMLCOMM" "$out/moc"
"${py[@]}" "$e/featuredates/run.py" "${inputs[@]}" "$out/dates" "${opts[@]}"
"${py[@]}" "$f/linked_dates.py" "${inputs[@]}" "$out/dates" "${opts[@]}" --pairs 2 --out "$out/linked.json"
"${py[@]}" "$f/check_results.py" "$out/linked.json" --parent "$out/dates/report.json.gz" --source "$QMLCOMM"
"${py[@]}" "$f/body_pair.py" "${inputs[@]}" "${opts[@]}" --pairs 2 --reverse --out "$out/body.json"
"${py[@]}" "$f/check_results.py" "$out/body.json" --parent "$out/body.parent.json.gz" --source "$QMLCOMM"
```

Each pair reverses the previous order. GCC starts the first scenario, batch
the second. Порядок чередуется. Первый сценарий начинает GCC, второй — опыт.
Both checks / Обе проверки должны показать `parent_checked` и `sources_checked`
со значением `true`.
