#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the packaged user commands in a fresh CMake directory."""
from argparse import ArgumentParser
import gzip
from itertools import islice
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from mixed_cases import EXE,setup,sequence,edits,sha,need
from assemble import VERSION


def execute(root,package):
    src=root/"src"
    build=root/"build"
    setup(src)
    cli=package/"usr/bin"
    plan=cli/"igcc-lab-plan"
    report=cli/"igcc-lab-report"

    def query(*cmd):
        p=subprocess.run(cmd,capture_output=True,cwd=root,env=edits.qml.ENV,timeout=40)
        need(not p.returncode and not p.stderr,(p.returncode,p.stderr[-280:]))
        return p.stdout

    query("cmake","-S",src,"-B",build,"-G","Ninja","-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
          "-DCMAKE_CXX_COMPILER=/usr/bin/ig++","-DCMAKE_CXX_COMPILER_LAUNCHER=/usr/bin/igcc-lab-launch",
          "-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON","-DCMAKE_UNITY_BUILD=OFF","-DCMAKE_BUILD_TYPE=Debug")
    db=build/"compile_commands.json"
    before=sha(db)
    flags=["--guards","--keep",src/"main.cpp"]
    data=dict(format=1,files={p.name:sha(p) for p in (plan,report,Path(__file__))},
              plain=json.loads(query(plan,build,"--json")),
              planned=json.loads(query(plan,build,*flags,"--json")),runs=[])
    need(sha(db)==before,"planner wrote to the database")
    need("общей группе" in query(plan,build,"--lang","ru","--guards","--keep",
                                src/"private/a.cpp").decode(),"Russian preflight")
    session={}
    with edits.builder(root,build,"checked",session,
                       interactive_command=["igcc-lab","edit",build,"--overlap",*flags]) as step:
        for expected in islice(sequence(src),4):
            step()
            p=subprocess.run([build/EXE],capture_output=True,timeout=5)
            need(p.returncode==expected and not p.stderr and not p.stdout,"execution")
            data["runs"].append(p.returncode)
    trace=root/"complete.json"
    trace.write_text(json.dumps(session["report"]))
    data["summary"]=json.loads(query(report,trace,"--json"))
    for lang,fragment in (("en","Selected file"),("ru","Выбранный файл")):
        text=query(report,trace,"--lang",lang,"--details").decode()
        need(fragment in text and "--guards" in text and str(root) not in text,"report language")
    return data


def validate(d):
    for name,shared in (("plain",6),("planned",12)):
        p=d[name]
        need(p["version"]==VERSION and p["launcher"]=="expected" and p["ninja"] and p["rows"]==13
             and p["shared"]==shared and p["guarded"]==shared-6 and p["single_prefix"]==13-shared
             and p["keep"]==("none" if name=="plain" else "eligible"),"preflight results")
    s=d["summary"]
    need(d["format"]==1 and d["runs"]==[12,13,14,15] and s["closed"] and s["steps"]==4 and
         s["version"]==VERSION and s["checked"] and s["guards"] and s["keep"] and s["overlap"] and
         s["failed"]==s["last_status"]==0 and not s["different"] and s["launched"]==16 and
         s["verified"]==s["served"]>=14 and s["special"]["guarded"]>=6 and
         s["special"]["retained"]==2 and s["special"]["retained_reuse"]==1,"report")
    print("packaged tools",s["verified"],"verified compilations, values",d["runs"])


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("package",type=Path)
    cli.add_argument("output",type=Path)
    o=cli.parse_args()
    with TemporaryDirectory() as folder:
        example=execute(Path(folder).resolve(),o.package.resolve(strict=True))
    validate(example)
    raw=json.dumps(example,sort_keys=True,separators=(",",":")).encode()
    need(not re.search(rb"/(tmp|work|home|Users|Volumes)/|192\.168\.|ssh-ed25519",raw),"private records")
    with o.output.open("xb") as out:
        out.write(gzip.compress(raw,mtime=0))
