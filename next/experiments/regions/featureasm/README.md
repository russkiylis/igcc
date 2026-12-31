# Inputs that only the assembler reads

**A C++ dependency file and even GCC's assembly text can stay byte-identical while the object changes.** The GNU assembler reported the extra inputs in all four Debian examples. [По-русски](#входные-файлы-которые-читает-только-ассемблер)

A small example uses adjacent C++ string literals.

~~~cpp
__asm__(".inc" "bin \"blob.bin\"");
~~~

The combined string requests bytes from a local file during assembly. Searching raw C++ for the literal directive misses this case. Changing only the payload leaves the C++ source, GCC frontend dependencies and assembly unchanged, but changes the bytes in the object. The same problem occurs with a nested assembler include.

## Debian amd64 results

The [standalone probe](probe_as.py) uses synthetic files in a disposable directory. It checks ordinary compiler output first. It then requests a separate dependency list using GNU `as --MD` and the driver's `-Wa,--MD,driver.d` option. For each input state the options must leave the object unchanged relative to the corresponding plain command.

| Transition | Same frontend evidence | Different .o | GNU as named the input | Driver forwarded the request |
| --- | --- | --- | --- | --- |
| Replace binary payload | Yes | Yes | Yes | Yes |
| Edit an included assembly file | Yes | Yes | Yes | Yes |
| Edit a nested assembly include | Yes | Yes | Yes | Yes |
| Create a higher-priority include | Yes | Yes | Yes | Yes |

**All eight external-input states were refused by the conservative screen.** The unmodified plain case also failed the strict single-input requirement on this machine. The probe therefore did not authorize any fast path. This check is diagnostic and has no effect on the installed compiler or the frozen Qt measurements.

The shadowing example matters even with a correct list of opened files. The previous input still exists and its hash has not changed. A newly appearing file now wins the search. A broader cache must record both successful and unsuccessful searches, including assembler inputs, or delegate those commands to ordinary compilation. Seeing a few directives in a depfile is not a general proof of completeness.

## Reproduce

~~~sh
lab=next/experiments/regions/featureasm
python3 -B -Werror -m unittest discover -s "$lab" -v
python3 -B -Werror "$lab/probe_as.py" \
  --cxx /usr/lib/igcc/toolchains/16/bin/g++ --scratch /work --shape
~~~

Use a trusted driver with GNU as. The command creates and removes a private subdirectory inside the scratch parent. The optional `--shape` counters describe the plain dependency syntax without printing paths.

On macOS the [cross check](probe_cross.py) used an instrumented GNU 16 Linux frontend and produced separate x86-64 ELF objects from the same source using Clang. GCC's assembly, depfile and previous shared input stamp all matched after the payload changed. The Clang objects differed. The Debian experiment above tested GNU assembly and native object generation directly.

~~~sh
python3 -B -Werror "$lab/probe_cross.py" \
  --frontend /path/to/instrumented/cc1plus --scratch /private/tmp
~~~

# Входные файлы, которые читает только ассемблер

**На Debian amd64 во всех четырёх примерах объект изменился, хотя файл зависимостей C++ и ассемблерный текст GCC остались прежними.** Ассемблер прочитал дополнительные данные уже после работы препроцессора.

В коротком примере выше C++ объединяет соседние строки. Поэтому простой поиск директивы в исходнике ничего не находит. В момент сборки объекта ассемблер добавляет байты внешнего файла. Достаточно изменить их, чтобы старый объект стал неверным.

На стенде по очереди меняли двоичные данные, подключаемый файл ассемблера, вложенный файл и приоритет поиска. В последнем случае создали новый файл раньше прежнего в порядке поиска. Старый сохранился, его содержимое тоже не изменилось.

GNU as сообщил о дополнительных входах во всех четырёх случаях. Сработала и передача параметра через G++. Для каждой версии сверили байты объектов с обычной командой. Осторожная проверка отказала в использовании кеша для всех восьми состояний. На этом стенде даже простой пример без дополнительных входов не прошёл строгое условие единственного входного файла. Пробник пока не разрешает быстрый путь.

Для общего кеша придётся проверять ещё и пропущенные при поиске пути либо сразу передавать такие команды обычному компилятору. Список открытых файлов не покажет появление нового заголовка с более высоким приоритетом. В установленных пакетах и в зафиксированной серии с Qt этот опыт ничего не меняет.

[Команды выше](#reproduce) используют отдельные временные файлы. На macOS дополнительно проверили историю поиска настоящего кросс-компилятора GNU 16. Она принимала старый результат после правки данных. Объекты ELF для той же маленькой программы независимо собрали через Clang. Полная проверка с GNU as прошла на Debian.
