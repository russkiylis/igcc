# A header can change without a new inode

**A live lab2 session could compile the wrong program.** A system include path went through a symlink. We moved that link between two names of the *same file*. GCC shortened the resolved name and then looked for a quoted header beside it. The old and new directories had different answers. No change to the shared header's contents or inode was necessary.

| Three-file CMake program | First run | After switching the link | Second build |
|---|---:|---:|---|
| lab2 | 14 | **14** | Stale result |
| lab2 with `--check` | 14 | 42 | Detected mismatch, retried, reported failure |
| Corrected engine | 14 | 42 | Dropped state, used a fresh compilation |
| Corrected engine with `--check` | 14 | 42 | Same |
| Clean reference after the change | | 42 | |

Use a clean build to replace any suspect objects from lab2. End the session before changing include roots. The [test](alias_app.py) uses the same launcher and compiler flags in all four trials. The [repair](resolved.inc) records the effective name returned by GCC for system headers and repeats the choice before reuse. A matching file identity alone is insufficient. Of [11 targeted changes](aliases.py), four produced stale results before the fix. The repair refused those four and reused the other seven correctly. We assume a stable filesystem while compiling. This is a check between requests, not an atomic snapshot.

## Two very different files from Qt Creator

The old parser also refused some valid sessions. During lookup it opened a directory with a header's name. GCC skips that entry and continues. We now [track that directory](directory.inc) as a failed search, check its attributes and require that it still opens as a directory. Fourteen [cases](changes.py) cover edits, permissions, a new header earlier in the search, link changes and precompiled headers. Three allowed reuse. The other eleven discarded the prefix, including a new `.gch` file or directory.

| Qt Creator 16.0.1, Lua plugin | Edits | exp2 | Reuse including setup | Ratio |
|---|---:|---:|---:|---:|
| `messagemanager.cpp`, directory change alone | 6 | 10.260 s | 5.041 s | 2.035× |
| `settings.cpp`, directory change alone | 3 | 59.563 s | 59.883 s | 0.995× |
| `messagemanager.cpp`, both fixes | 6 | 10.253 s | 5.067 s | 2.024× |

Medians of four paired sessions per row. One translation unit per edit, `-O0 -g0`, x86-64, one compilation at a time. Includes the first preparation of parsed headers, 1.356 s in the last row. No PCH, object cache or linking. Source versions change compiled string literals. Object bytes, dependencies, status and diagnostics are checked for each edit. These are local experimental compilers before BOLT. The second row shows no speedup.

## Reproduce

Run the offline checks from this folder with Python 3.11 or newer. Additional source arguments check the transformations and archive inputs.

```sh
python3 -B test_search.py
python3 -B verify_search.py
python3 -B verify_search.py --files "$WORK/fast/files.cc" --creator "$CREATOR"
```

For the live tests, start from a private copy of the [lab2 build environment](../../launch/) with lab2 installed. In the commands below, `$WORK/watch` is the output of the watch build and `$WORK/fast` is the output of the launch build before BOLT. Use the pinned Qt Creator source tarball as `$CREATOR` and fresh output paths.

```sh
for variant in trace directory resolved
do
  bash build "$WORK" "$WORK/fast" "$WORK/watch" "$WORK/$variant" "$variant"
done
python3 -B reasons.py "$CREATOR" "$WORK/trace/cxx" reasons.json.gz
python3 -B aliases.py /usr/lib/igcc-lab/cxx before.json.gz --observe
python3 -B aliases.py "$WORK/resolved/cxx" after.json.gz
python3 -B alias_app.py "$WORK/resolved/cxx" cmake.json.gz
for variant in directory resolved
do
  python3 -B changes.py "$WORK/$variant/cxx" "$variant-changes.json.gz"
  python3 -B time_search.py "$CREATOR" "$WORK/$variant/cxx" "$variant-messages.json.gz" --case messagemanager --rounds 4 --count 6
done
python3 -B time_search.py "$CREATOR" "$WORK/directory/cxx" settings.json.gz --case settings --rounds 4 --count 3
```

## По-русски

**В lab2 можно было получить программу со старым значением.** В нашем примере ссылка в системной папке указывала на общий заголовок. Мы поменяли путь к нему. Файл остался тем же, а соседний заголовок, который он подключал через кавычки, оказался другим. Обычная сборка вернула 42. Lab2 повторно использовал старое состояние и вернул 14. В режиме `--check` он увидел расхождение, пересобрал правильный объект и сообщил об ошибке.

Исправленный компилятор повторяет выбор имени так же, как GCC. После смены пути он отбрасывает состояние и получает 42 в обоих режимах. Проверили 11 вариантов со ссылками. Все четыре случая с устаревшим результатом теперь приводят к отказу от повторного использования. Остальные семь по-прежнему работают. Если ты менял пути во время сессии lab2, закрой её и пересобери проект начисто. Менять заголовки прямо во время компиляции всё ещё нельзя считать безопасным.

Ещё одна причина отказов всплыла в плагине Lua из Qt Creator. При поиске заголовка попадалась папка с таким же именем. GCC идёт дальше, а lab2 отказывался сохранять разбор. Теперь компилятор отдельно проверяет, что папка по-прежнему доступна и не превратилась в файл. На шести правках `messagemanager.cpp` время сократилось с 10,25 до 5,07 с вместе с подготовкой. На трёх правках `settings.cpp` выигрыш не получился. В таблице выше приведено время компиляции, без линковки. Команды запуска и проверки сохранены рядом с результатами.
