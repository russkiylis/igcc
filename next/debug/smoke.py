#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise a packaged igcc-lab edit, including the running linked application and a failed edit."""
from argparse import ArgumentParser
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import select
import subprocess
from tempfile import TemporaryDirectory, TemporaryFile
from time import monotonic

LIB = Path("/usr/lib/igcc-lab")
TARGET = "editing"
CMAKE = """cmake_minimum_required(VERSION 3.20)
project(edit LANGUAGES CXX)
add_executable(editing main.cpp extra.cpp one.cpp two.cpp three.cpp)
target_include_directories(editing SYSTEM PRIVATE exported-interface)
target_compile_features(editing PRIVATE cxx_std_20)
set_source_files_properties(main.cpp PROPERTIES COMPILE_OPTIONS "-g;-gdwarf-4")
set_source_files_properties(extra.cpp PROPERTIES COMPILE_OPTIONS "-g3")
"""
HEAD = "#include <api.h>\n"
BODY = """int one(); int two(); int three(); int extra();
int main() {return number + extra() + one() + two() + three() + %d;}
"""
SECOND = '#include "own.h"\nint extra() {return %d;}\n'
ENV = dict(PATH="/usr/bin:/bin", LC_ALL="C", HOME="/nonexistent", IGCC_CACHE="0", IGCC_PIPE="0",
           CCACHE_DISABLE="1", SOURCE_DATE_EPOCH="1735689600")


def need(ok, why):
    if not ok:
        raise ValueError(why)


def run(args, folder, code=0):
    p=subprocess.run(args, cwd=folder, env=ENV, stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
    need(p.returncode==code, (p.returncode, code, p.stdout[-300:], p.stderr[-300:]))
    return p.stdout


def digest(data):
    return sha256(data).hexdigest()


def fixture(src):
    src.mkdir()
    (src/"CMakeLists.txt").write_text(CMAKE)
    (src/"own.h").write_text("#pragma once\nconstexpr int extra_value = 0;\n")
    (src/"empty.h").write_text("#pragma once\n")
    for name,value in (("a",14),("b",42),("exported-interface",90)):
        p=src/name
        p.mkdir()
        (p/"value.h").write_text(f"constexpr int number = {value};\n")
    (src/"a/api.h").write_text('#include "value.h"\n')
    os.link(src/"a/api.h",src/"b/api.h")
    link=src/"exported-interface/api.h"
    link.symlink_to(src/"a/api.h")
    (src/"common.h").write_text("constexpr int offset=0;\n")
    for n in ("one","two","three"):
        (src/(n+".cpp")).write_text('#include "common.h"\nint '+n+'() {return offset;}\n')
    (src/"main.cpp").write_text(HEAD+BODY%0)
    (src/"extra.cpp").write_text(SECOND%0)
    return link


def session(root, engine, launcher, check, jobs, overlap):
    root.mkdir()
    src, folder=root/"src",root/"build"
    link=fixture(src)
    run(["cmake","-S",src,"-B",folder,"-G","Ninja","-DCMAKE_CXX_COMPILER=/usr/bin/ig++",
         "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON","-DCMAKE_CXX_COMPILER_LAUNCHER="+str(launcher)],root)
    main, extra, report=src/"main.cpp",src/"extra.cpp",root/"results.json"
    args=["/usr/bin/python3","-IB",engine/"entry.py","edit",folder,"-j",str(jobs),
          "--target",TARGET,"--verbose","--report",report]
    if overlap:
        args.append("--overlap")
    if check:
        args.append("--check")
    records=[]
    with TemporaryFile() as log, subprocess.Popen(args,cwd=folder,env=ENV,stdin=subprocess.PIPE,
            stdout=log,stderr=subprocess.PIPE,start_new_session=True) as p:
        def step(expected, *, key=b"\n", shared=1, reuse=None, reason=None):
            if records:
                p.stdin.write(key)
                p.stdin.flush()
            out=b""
            deadline=monotonic()+120
            while b"Enter to rebuild" not in out:
                timeout=deadline-monotonic()
                need(timeout>0 and select.select([p.stderr],[],[],timeout)[0],"timeout")
                buf=os.read(p.stderr.fileno(),32768)
                if not buf:
                    log.seek(max(0,log.tell()-480))
                    raise ValueError(("session ended",len(records),out[-640:],log.read()))
                out=(out+buf)[-4096:]
            # The report must already be readable, including on a failed compile.
            data=report.read_bytes()
            need(report.stat().st_mode&0o777==0o600 and os.fsencode(root) not in data
                 and b"test-edit-error" not in data and b"main.cpp" not in data,"report privacy")
            doc=json.loads(data)
            need(doc["mode"]=="edit" and doc["version"]=="0.5.1~lab4" and
                 doc["overlap"]==(overlap and jobs>1) and "close_ns" not in doc and
                 len(doc["steps"])==len(records)+1,"live report")
            r=doc["steps"][-1]
            need((r["status"]==0)==(expected is not None) and r["served"]==shared and
                 r["verified"]==(shared if check else 0) and (reuse is None or r["reused"]==reuse)
                 and (not reason or reason in r["results"]), (len(records),r["results"],r["reused"],out[-300:]))
            for event in r["events"]:
                if event.get("overlap"):
                    need(overlap and jobs>1 and event["mode"]=="single" and records,"wrong overlap")
                    if event["result"]=="shared":
                        need(event["bytes"]>0 and 0<event["compare_ns"]<event["assemble_ns"] and
                             event["trial_ns"]==event["assemble_ns"]+event["frontend_ns"],"bad transport stats")
                if (overlap and jobs>1 and len(r["events"])==1 and event["result"] in
                        ("shared","diagnostic","changed search")):
                    need(event["overlap"],"overlap skipped")
            if expected is not None:
                run([folder/TARGET],folder,expected)
            records.append(dict(answer=expected,step=r))
            return r

        try:
            first=step(14,shared=3,reason="initial build")
            need(first["direct"]==2 and first["candidates"]==5,"cold build")
            main.write_text(HEAD+BODY%1)
            step(15,reuse=0)
            extra.write_text(SECOND%2)
            step(17,reuse=0)
            if jobs==2:
                extra.write_text(SECOND%5)
                main.write_text(HEAD+BODY%4)
                step(23,shared=2,reuse=2)
            else:
                main.write_text(HEAD+BODY%4)
                step(20,reuse=0)
            add=5 if jobs==2 else 2
            link.unlink()
            link.symlink_to(src/"b/api.h")
            main.write_text(HEAD+BODY%6)
            step(48+add,shared=0,reason="changed search")
            main.write_text(HEAD+BODY%7)
            step(49+add,reuse=0)
            main.write_text(HEAD+BODY%8)
            step(50+add,reuse=1)
            main.write_text(HEAD+'#error test-edit-error\n'+BODY%8)
            error=step(None,shared=0,reason="diagnostic")
            ev,=error["events"]
            need(ev["status"] and ev["diagnostic_bytes"]>0 and len(ev["diagnostic_sha256"])==64,"error metadata")
            main.write_text(HEAD+BODY%9)
            step(51+add,reuse=0)
            main.write_text(HEAD+BODY%10)
            refreshed=step(52+add,key=b"r\n",reuse=0)
            need(not refreshed["reused_plan"],"plan refresh")
            main.write_text(HEAD+'#include "own.h"\n'+BODY%11)
            step(53+add,reuse=0)
            step(53+add,shared=0,reuse=0)
            # Directives alone yield no C++ tokens at the proposed cut.
            extra.write_text(SECOND.replace("own.h","empty.h")%add)
            step(53+add,shared=0,reason="setup refused")
            p.stdin.write(b"q\n")
            p.stdin.flush()
            need(p.wait(timeout=20)==0,"session exit")
        finally:
            if p.poll() is None:
                p.kill()
        log.seek(0)
        text=log.read()
        need(b"test-edit-error" in text and b"igcc-resume:" not in text,"diagnostics not forwarded")
    final=json.loads(report.read_bytes())
    need(final["steps"]==[r["step"] for r in records] and final["close_ns"]>0,"incomplete result")
    def images():
        products={f.name:digest(f.read_bytes()) for f in (folder/"CMakeFiles/editing.dir").glob("*.cpp.o")}
        need(len(products)==5,"missing object")
        return dict(products,exe=digest((folder/TARGET).read_bytes()))
    live=images()
    run(["cmake","--build",folder,"--clean-first","-j",str(jobs)],root)
    run([folder/TARGET],folder,53+add)
    need(images()==live,"fresh build differs")
    print(jobs,"jobs, checked",check,"overlap",overlap,"steps",len(records),"program and objects verified",flush=True)
    return dict(jobs=jobs,check=check,overlap=overlap,steps=records,products=live)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--engine",type=Path,default=LIB)
    cli.add_argument("--launcher",type=Path,default=Path("/usr/bin/igcc-lab-launch"))
    cli.add_argument("--out",type=Path)
    o=cli.parse_args()
    engine,launcher=o.engine.resolve(strict=True),o.launcher.resolve(strict=True)
    data=dict(format=1,script=digest(Path(__file__).read_bytes()),cc1plus=digest((engine/"cc1plus").read_bytes()),
              launcher=digest(launcher.read_bytes()),sessions=[])
    with TemporaryDirectory() as tmp:
        for jobs in (1,2):
            for check in (False,True):
                for overlap in (False,True):
                    directory=Path(tmp)/str(len(data["sessions"]))
                    data["sessions"].append(session(directory,engine,launcher,check,jobs,overlap))
    if o.out:
        with o.out.open("xb") as f:
            f.write(gzip.compress((json.dumps(data,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
