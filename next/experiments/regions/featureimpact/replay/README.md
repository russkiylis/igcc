# Recheck several changed inputs at once

**All 40 eligible assembly files and depfiles matched the recorded GCC control.** The index also made the same choices as the existing lookup across 64 combinations of real filesystem changes on six synthetic commands. [По-русски](#проверка-нескольких-изменений-сразу)

### What was checked

* [Historical Qt run](archive.py). Read the original private macOS cross-compiler records for 45 clean commands. Verify the sealed input records and the original single-feature edit with [the unchanged evidence rule](../../featureholdout/holdout.py). Check the index against all 45 decisions and the 40 accepted output pairs against the independent assembly and depfile digests, including success and empty diagnostics. These were cross-compiler assembly outputs. The native CMake launcher expects ELF objects, so the archive does not exercise its command key.
* [Policy comparison](test_selective.py). Use the actual neutral store, CMake command profile and `holdout.lookup` on six commands. The histories, ELF-like payloads and tool identities are synthetic. Change real files in a temporary directory. Combine each of four selected-header states with all subsets of two edited sources, one shared header change and one newly available search result. Compare every command's product digest and full depfile, including refusals. A future configuration duplicate with a UTF-8 BOM excludes its own observer. Repeated visits and observed macros also exclude their own observers.
* Two stricter checks deliberately differ from the existing lookup. Retargeting a link to another name for the same inode and adding a dangling link where a missing path had been observed both exclude affected commands. The [real GCC path experiment](../../featurepaths/) shows why the first matters.

### How many candidates could survive two additional source edits?

| Remaining candidates | Source pairs |
| ---: | ---: |
| 38 | 780 |
| 39 | 200 |
| 40 | 10 |

Each primary belonged to one command in this fixture. In the last ten cases both commands already needed rebuilding. All 990 masks matched a full scan over the individual recorded path sets. This part is a projection from [the same archive](../), with **no extra compilations or timing claims**. [Aggregate result](mac.json).

### Boundaries

[The reference index](selective.py) is read-only. First validate one immutable generation and its original command evidence. Bind every path spelling, including failed lookups and depfile entries, to every command that observed it. Check all still-relevant routes and bytes again on an externally frozen tree. A changed observation removes its owners from independently eligible commands. Header timestamps matter even where changing only a source timestamp is admissible. Ambiguous global state, a replaced selected header or an unsupported selected edit produces no hits.

The caller must freeze inputs continuously from the original trace through index capture, then for each later lookup through use of its results. The sealed evidence and tool identities must stay trusted. The historical archive lacks original component-by-component route stamps, so the replay checks current route consistency only. An incomplete compiler trace, external assembler reads, generated inputs in flight and arbitrary C++ header edits remain out of scope. No installer, launcher or benchmark behavior changes.

### Reproduce

From this directory, use Python 3.11 or later. The tests use only committed data and temporary files. Reproducing the historical comparison additionally requires the original private, unchanged `dates1` tree.

```sh
python3 -B -Werror -m unittest discover -v
python3 -B -Werror archive.py "${DATES1:?set DATES1 to the original trace directory}" | diff -u mac.json -
```

# Проверка нескольких изменений сразу

**На старом прогоне Qt совпали все 40 допустимых пар из ассемблерного файла и списка зависимостей.** Для 45 успешно проверенных команд заново сверили исходные записи, решение по изменённому флагу и независимые результаты GCC. Кросс-компилятор на Mac выдавал ассемблер. Профиль CMake с ELF-объектами к этому архиву неприменим.

Для сравнения с настоящим `holdout.lookup` подготовили шесть синтетических команд. Протокол компилятора, идентификаторы инструментов и содержимое объектов искусственные. Файлы на диске менялись по-настоящему. Проверили четыре состояния конфигурации во всех сочетаниях с правками двух исходников, общего заголовка и появлением прежде отсутствовавшего файла. Во всех 64 вариантах для каждой команды совпали решение, отпечаток результата и байты зависимостей.

В двух дополнительных опытах ужесточили отказ. Если символьная ссылка стала вести на другое имя того же файла или на месте отсутствующего файла появилась оборванная ссылка, исключаем только команды, видевшие эти пути. У первого случая есть [воспроизведение на GCC](../../featurepaths/).

Если после изменения флага дополнительно отредактировать два исходника, [расчёт по архиву](mac.json) даёт от 38 до 40 кандидатов. Для 780 пар останется 38, для 200 пар останется 39. Ещё в десяти случаях обе команды уже требовали пересборки. Результаты по маскам сверены с полным обходом каждой из 990 пар. Дополнительные компиляции для этого расчёта не запускались. Выигрыш во времени не измеряли.

Индекс проверяет все ещё значимые имена и содержимое файлов. Он умеет только убирать команды из числа уже допустимых. Дерево нужно зафиксировать с начала записи до создания индекса, а затем на всё время каждой проверки и использования результатов. В старом архиве нет исходных снимков компонентов путей. Для него можно сверить лишь текущее состояние маршрутов. Неполные журналы, внешние входы ассемблера, параллельная генерация заголовков и произвольные изменения конфигурации пока за пределами опыта. Этот код ничего не восстанавливает на диск и не меняет поведение пакета. [Команды проверки приведены выше](#reproduce).
