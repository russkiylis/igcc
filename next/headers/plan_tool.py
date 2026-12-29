#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a single read-only lab5 preflight command from the tested lab4 reporter."""
from argparse import ArgumentParser
from pathlib import Path

from assemble import NEXT,VERSION,change

REPORT=NEXT/"tools/plan_report.py"
IMPORTS='''LIB=Path(__file__).resolve().parents[1]/"lib/igcc-lab"
sys.path.insert(0,str(LIB))
try:
    import editor,plan,planner,routes,session
    from gate import Guarded
except ImportError:
    raise SystemExit("Install the matching igcc-lab package.") from None

'''
KEEP='''
    if data["keep"]!="none":
        status={
            "eligible":lang("one eligible file with initial includes","файл с подходящими #include"),
            "shared":lang("already in a shared group","файл уже находится в общей группе"),
            "no_prefix":lang("no eligible individual prefix","нет подходящего начала файла"),
            "outside":lang("no individual route","отдельный разбор недоступен"),
        }
        out.append("--keep  "+status[data["keep"]])
    if data["guards"]:
        out.append(lang("Files with simple #ifndef guards","Файлов с простым #ifndef")+
                   "  "+str(data["guarded"]))
'''


def source():
    s=REPORT.read_text()
    start=s.index("NEXT=Path(")
    end=s.index("VERSION=")
    s=s[:start]+IMPORTS+s[end:]
    s=change(s,"#!/usr/bin/env python3","#!/usr/bin/python3 -I")
    s=change(s,'VERSION="0.5.1~lab4"','VERSION="'+VERSION+'"')
    s=s.replace("lab4","lab5")
    s=change(s,"def inspect(folder,env,minimum=3,simulate=False):",
             "def inspect(folder,env,minimum=3,simulate=False,guards=False,keep=None):")
    s=change(s,"planner.select(rows,folder,env,minimum)",
             "planner.select(rows,folder,env,minimum,guards=guards)")
    s=change(s,"    skip=Counter()",'''    skip=Counter()
    key_file=None
    retention="none"
    if keep is not None:
        key_file=keep.resolve(strict=True)
        plan.need(key_file.is_file() and key_file.suffix==".cpp","expected a .cpp file")
        requested=selected.get(str(key_file))
        retention=("outside" if not requested else
                   "shared" if requested.mode!="single" else "no_prefix")''')
    s=change(s,"                editor.boundary(data)",
             "                editor.boundary(data)\n                if task.path==key_file:\n"
             '                    retention="eligible"')
    s=change(s,"    return dict(format=1,version=VERSION,",
             "    return dict(format=2,guards=guards,keep=retention,\n"
             "                guarded=sum(isinstance(t,Guarded) for t in tasks.values()),\n"
             "                version=VERSION,")
    s=change(s,'    if data["skipped"]:',KEEP+'    if data["skipped"]:')
    s=change(s,'    cli.add_argument("--lang",',
             '''    cli.add_argument("--guards",action="store_true",help="estimate with the --guards edit option")
    cli.add_argument("--keep",type=Path,metavar="FILE.cpp",help="check individual parser eligibility")
    cli.add_argument("--lang",''')
    s=change(s,"opts.minimum,opts.assume_igxx)","opts.minimum,opts.assume_igxx,opts.guards,opts.keep)")
    s=change(s,"Check directory, compile_commands.json and lab5 version.",
             "Check the build directory, compile_commands.json, --keep path and lab5 version.")
    s=change(s,"Проверь каталог, compile_commands.json и версию lab5.",
             "Проверь каталог сборки, compile_commands.json, путь --keep и версию lab5.")
    compile(s,"igcc-lab-plan","exec")
    return s.encode()


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("out",type=Path)
    path=cli.parse_args().out
    data=source()
    with path.open("xb") as f:
        f.write(data)
    path.chmod(0o755)
