#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Estimate lab4 edit coverage in a trusted, existing CMake/Ninja project. Never run its commands."""
from argparse import ArgumentParser
from collections import Counter
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import sys

sys.dont_write_bytecode=True
NEXT=Path(__file__).resolve().parents[1]
if (NEXT/"debug/runtime/planner.py").is_file():
    sys.path[:0]=[str(NEXT/k) for k in ("debug/runtime","launch","lab","experiments/resume")]
else:
    # Allow the file to run on its own alongside the Debian add-on.
    lib=Path("/usr/lib/igcc-lab")
    if not all((lib/(x+".py")).is_file() for x in ("session","editor","plan","planner","routes")):
        raise SystemExit("Use an igcc checkout or install igcc-lab 0.5.1 lab4.")
    sys.path.insert(0,str(lib))
try:
    import editor,plan,planner,routes,session
except ImportError:
    raise SystemExit("Use an igcc checkout or install igcc-lab 0.5.1 lab4.") from None

VERSION="0.5.1~lab4"
DRIVER=re.compile(r"(?:/usr/bin/)?(?:g\+\+|c\+\+)(?:-(?:13|14|15|16))?")
MODES=("literal","nested","qml","single")
REASONS={
    "off":("Session disabled by environment","Сессия отключена окружением"),
    "row":("Malformed or missing fields","Не хватает полей команды"),
    "source":("Other than a .cpp file","Файл с другим расширением"),
    "duplicate":("Source or object used more than once","Повтор исходника или объекта"),
    "directory":("Other working directory","Другая рабочая папка"),
    "path":("Unsupported source or object name","Не подходит путь к исходнику или объекту"),
    "ending":("Unsupported command or output arguments","Не подходит команда или запись выходных файлов"),
    "compiler":("Other compiler or wrapper","Другой компилятор или обёртка"),
    "pch":("Precompiled header or forced include","PCH или принудительный заголовок"),
    "lto":("Link-time optimization flags","Флаги межмодульной оптимизации"),
    "debug":("Other debug flags","Другие флаги отладки"),
    "flags":("Other unsupported options","Остальные неподдерживаемые флаги"),
    "group":("Build-tree file without a usable group","Файл внутри сборки без подходящей группы"),
    "missing_prefix":("No usable initial includes","Нет подходящих начальных #include"),
    "unreadable":("Source unavailable or outside size limits","Исходник недоступен или слишком велик"),
}


def cache(folder):
    try:
        raw=plan.regular(folder/"CMakeCache.txt",8<<20)
    except (OSError,ValueError):
        return "unknown"
    values=re.findall(rb"^CMAKE_CXX_COMPILER_LAUNCHER:[^=\r\n]*=([^\r\n]*)",raw,re.M)
    if not values or values==[b""]:
        return "unset"
    return "expected" if values in ([b"/usr/bin/igcc-lab-launch"],[b"igcc-lab-launch"]) else "custom"


def assumed(row):
    if not isinstance(row,dict):
        return row,False
    args=row.get("arguments")
    if args is None and isinstance(row.get("command"),str) and len(row["command"])<=1<<20:
        try:
            args=routes.split_command(row["command"])
        except ValueError:
            return row,False
    if (isinstance(args,list) and args and isinstance(args[0],str)
            and DRIVER.fullmatch(args[0]) and not {"arguments","command"}<=row.keys()):
        result=dict(row,arguments=["/usr/bin/ig++",*args[1:]])
        result.pop("command",None)
        return result,True
    return row,False


@lru_cache(maxsize=2048)
def problem(driver,flags):
    if driver not in routes.COMPILERS:
        return "compiler"
    if planner.options(driver,flags) is not None:
        return ""
    for a in flags:
        if a.startswith(("-include","-imacros","-fpch")):
            return "pch"
        if a.startswith(("-flto","-fuse-linker-plugin")):
            return "lto"
        if a.startswith("-g") and a not in planner.DEBUG and a!="-g0":
            return "debug"
    return "flags"


def reason(row,folder,duplicates):
    if not isinstance(row,dict) or not all(isinstance(row.get(k),str) for k in ("file","output")):
        return "row"
    if not row["file"].endswith(".cpp"):
        return "source"
    if any(dupe[row[k]]>1 for k,dupe in duplicates.items()):
        return "duplicate"
    if row.get("directory")!=str(folder):
        return "directory"
    try:
        # Use the actual session decoder. The callback only classifies its rejection.
        common,_=planner.decode(row,folder,lambda driver,flags: (flags,False))
    except (TypeError,ValueError) as exc:
        return "path" if str(exc) in ("invalid CMake paths","invalid source","invalid output") else "ending"
    return problem(common[3],common[4]) or "group"


def disabled(env):
    keys={k for k in routes.BLOCK_ENV if k in env}
    # Test each known toggle with the shipped environment predicate.
    keys.update(k for k in ("IGCC_DISABLE","IGCC_GCC","IGCC_TRACE","IGCC_CACHE","IGCC_PIPE")
                if k in env and not routes.enabled({k:env[k]}))
    if "IGCC_LAB_SESSION" in env:
        keys.add("IGCC_LAB_SESSION")
    return sorted(keys)


def inspect(folder,env,minimum=3,simulate=False):
    plan.need(session.VERSION==VERSION,"version")
    plan.need(type(minimum) is int and minimum>=2,"minimum")
    folder=Path(folder).resolve(strict=True)
    db=folder/"compile_commands.json"
    index=routes.Index(folder,env,minimum)
    key=index.fingerprint()
    rows=json.loads(plan.regular(db,plan.MAX_DB))
    plan.need(isinstance(rows,list) and len(rows)<=250000,"invalid table")
    substitutions=0
    if simulate:
        for i,row in enumerate(rows):
            rows[i],changed=assumed(row)
            substitutions+=changed
    blocked=disabled(env)
    tasks={} if blocked else planner.select(rows,folder,env,minimum)
    selected={str(t.path):t for t in tasks.values()}
    plan.need(len(selected)==len(tasks),"duplicate selections")
    seen={k:Counter(r[k] for r in rows if isinstance(r,dict) and isinstance(r.get(k),str))
          for k in ("file","output")}
    modes=Counter(t.mode for t in tasks.values())
    skip=Counter()
    groups=Counter(t.group for t in tasks.values() if t.mode!="single")
    for row in rows:
        if blocked:
            skip["off"]+=1
            continue
        path=row.get("file") if isinstance(row,dict) else None
        task=selected.get(path) if isinstance(path,str) else None
        if task is None:
            skip[reason(row,folder,seen)]+=1
        elif task.mode=="single":
            try:
                data=plan.regular(task.path,plan.MAX_SOURCE,editor.LIMIT+1)
            except (OSError,ValueError):
                skip["unreadable"]+=1
                continue
            try:
                editor.boundary(data)
            except ValueError:
                skip["missing_prefix"]+=1
    plan.need(index.fingerprint()==key,"changed database")
    ready=modes["single"]-skip["missing_prefix"]-skip["unreadable"]
    plan.need(ready>=0 and len(rows)==sum(skip.values())+sum(groups.values())+ready,"incomplete accounting")
    return dict(format=1,version=VERSION,minimum=minimum,simulate=simulate,changed=substitutions,
                launcher=cache(folder),ninja=(folder/"build.ninja").is_file(),blocked=blocked,
                rows=len(rows),candidates=len(tasks),groups=len(groups),shared=sum(groups.values()),
                modes={k:modes[k] for k in MODES},single_prefix=ready,skipped=dict(sorted(skip.items())))


def render(data,ru=False):
    def lang(a,b):
        return b if ru else a

    labels={
        "expected":lang("normal path","обычный путь"),
        "custom":lang("custom value","другое значение"),
        "unset":lang("not found","не задан"),
        "unknown":lang("unknown","неизвестно"),
    }
    names=[
        lang("Entries in the database","Строк в базе"),
        lang("Commands selected by the planner","Команд отобрал планировщик"),
        lang("Possible shared-header groups","Возможных групп заголовков"),
        lang("Files in these groups","Файлов в группах"),
        lang("  Same first include","  Один первый заголовок"),
        lang("  Shared inside a private header","  Общий файл внутри своего заголовка"),
        lang("  Generated QML, checked at build time","  QML, проверка во время сборки"),
        lang("Individual candidates with initial includes","Одиночных файлов с начальными #include"),
        lang("Other entries","Прочих строк"),
    ]
    rows=[data[k] for k in ("rows","candidates","groups","shared")]
    rows+=[data["modes"][k] for k in MODES[:3]]
    rows+=[data["single_prefix"],sum(data["skipped"].values())]
    out=["igcc-lab "+VERSION+"  /  edit"]
    if data["simulate"]:
        out.append(lang("Estimate only. Compiler substitutions in memory",
                        "Только оценка. Замен компилятора в памяти")+"  "+str(data["changed"]))
    out.append("CMAKE_CXX_COMPILER_LAUNCHER  "+labels[data["launcher"]])
    if not data["ninja"]:
        out.append(lang("Missing build.ninja. Configure with -G Ninja.",
                        "Нет build.ninja. Настрой проект с -G Ninja."))
    if data["launcher"]!="expected":
        out.append(lang("Check target launchers or use -DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/igcc-lab-launch.",
                        "Проверь запуск у целей или задай -DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/igcc-lab-launch."))
    if data["blocked"]:
        out.append(lang("Check your environment","Проверь окружение")+"  "+", ".join(data["blocked"]))
    out+=["",*(f"{v:>7}  {k}" for k,v in zip(names,rows))]
    if data["skipped"]:
        out+=["",lang("Why entries were set aside","Почему часть строк не подошла")]
        for k,v in sorted(data["skipped"].items(),key=lambda kv:(-kv[1],kv[0])):
            out.append(f"{v:>7}  "+REASONS[k][int(ru)])
    out+=["",lang("The planner also counts individual files before checking their includes.",
                  "Планировщик учитывает одиночные файлы до проверки их заголовков."),
          lang("Groups can help clean builds. Individual files need an edit. Actual reuse can be lower.",
               "Группы могут помочь с нуля. Одиночным файлам нужна правка. Реальных повторов может быть меньше.")]
    return "\n".join(out)


def main(argv=None):
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("directory",type=Path,help="trusted CMake build directory with compile_commands.json")
    cli.add_argument("--minimum",type=int,default=3,help="minimum files per group as in edit")
    cli.add_argument("--assume-igxx",action="store_true",help="estimate with common GNU C++ driver names replaced in memory")
    cli.add_argument("--lang",choices=("ru","en"),default="en",help="summary language")
    cli.add_argument("--json",action="store_true",help="print only counts and setup categories as JSON")
    opts=cli.parse_args(argv)
    ru=opts.lang=="ru"
    try:
        data=inspect(opts.directory,dict(os.environ),opts.minimum,opts.assume_igxx)
    except (KeyError,TypeError,ValueError,OSError,RecursionError,RuntimeError,OverflowError):
        print("Проверь каталог, compile_commands.json и версию lab4." if ru else
              "Check directory, compile_commands.json and lab4 version.",file=sys.stderr)
        return 2
    print(json.dumps(data,sort_keys=True) if opts.json else render(data,ru))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
