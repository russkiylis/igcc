#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Change a template instantiation twice in each C++ mode with debug info and --check."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from layout import LAUNCH, VERSION
import mixed
from mixed import CXX, digest, edits, qml, require
sys.path.insert(0,str(LAUNCH))
import languages as lang
from languages import CASES, DIALECTS, TEST, LAUNCH as CLIENT

DEBUG=("-g", "-g -gdwarf-4", "-g1", "-g2", "-g3", "-ggdb", "-gdwarf-5")
BATCH=2


def versions():
    base=(TEST/"standards/probe.cpp").read_text()
    require(base.count("values.back() * 7")==1 and base.count("== 42")==2,"probe changed")
    return {k:lang.START+base.replace("values.back() * 7","values.back() * "+str(k))
                            .replace("== 42","== "+str(6*k)) for k in (7,8,9)}


def fixture(root):
    lang.setup(root)
    rules=root/"CMakeLists.txt"
    text=rules.read_text()
    for i in range(len(CASES)):
        flag=f"target_compile_options(case{i} PRIVATE -O1 -g0"
        require(text.count(flag)==1,"missing target")
        text=text.replace(flag,flag[:-3]+DEBUG[i%len(DEBUG)])
    rules.write_text(text)
    update(root,7)
    return {str(p.relative_to(root)):digest(p.read_bytes()) for p in sorted(root.rglob("*")) if p.is_file()}


def update(src,k,indices=None):
    body=versions()[k]
    for i in (range(len(CASES)) if indices is None else indices):
        (src/f"case{i}/main.cpp").write_text(body)


def collect(folder,i,k):
    name,(opts,value,strict)=list(CASES.items())[i]
    target=f"case{i}"
    exe=folder/target
    output=lang.run(folder,exe)
    require(output==f"{value} {int(strict)} {6*k} igcc\n".encode(),(name,k,output))
    path=f"CMakeFiles/{target}.dir/{target}/main.cpp.o"
    lines=lang.run(folder,"ninja","-t","deps",path).splitlines()
    require(b"(VALID)" in lines[0] and len(lines)>2 and b".gch" not in b"".join(lines),"deps")
    return dict(binary=digest(exe.read_bytes()),result=output.decode().strip(),
                obj=digest((folder/path).read_bytes()),deps=digest(b"\n".join(lines[1:])))


def run(root):
    src,folder=root/"src",root/"build"
    qml.ENV.update(LC_ALL="C.UTF-8")
    doc=dict(format=1,script=digest(Path(__file__).read_bytes()),
             helpers=[digest(Path(m.__file__).read_bytes()) for m in (lang,edits)],
             fixture=fixture(src),source=lang.SOURCE_SHA,inputs=lang.inputs(),debug=list(DEBUG),
             edits=[digest(s.encode()) for s in versions().values()],
             reference=qml.compiler(CXX),engine=qml.compiler(Path("/usr/lib/igcc-lab/cxx")),
             client=digest(CLIENT.read_bytes()),products={},sessions=[])
    lang.run(root,"cmake","-S",src,"-B",folder,"-G","Ninja","-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
             "-DCMAKE_CXX_COMPILER="+str(CXX),"-DCMAKE_C_COMPILER=/usr/bin/igcc",
             "-DCMAKE_CXX_COMPILER_LAUNCHER="+str(CLIENT),"-DCMAKE_BUILD_TYPE=",
             "-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON","-DCMAKE_UNITY_BUILD=OFF")
    # Build all versions outside a session first. Leave the starting version installed.
    for k in (8,9,7):
        update(src,k)
        lang.run(root,"cmake","--build",folder,"--parallel","2")
        doc["products"][str(k)]={n:collect(folder,i,k) for i,n in enumerate(CASES)}
        print("direct",k,flush=True)
    for start in range(0,len(CASES),BATCH):
        indices=list(range(start,min(len(CASES),start+BATCH)))
        command=["igcc-lab","edit",folder]
        for i in indices:
            command+=["--target",f"case{i}"]
        item=dict(cases=[list(CASES)[i] for i in indices],steps=[])
        with edits.builder(root,folder,"checked",item,interactive_command=command) as step:
            for k in (8,9):
                update(src,k,indices)
                wall=step()
                products={list(CASES)[i]:collect(folder,i,k) for i in indices}
                require(all(doc["products"][str(k)][n]==v for n,v in products.items()),"changed product")
                item["steps"].append(dict(ns=wall,products=edits.fingerprint(products)))
        print(start,[s["results"] for s in item["report"]["steps"]],flush=True)
        doc["sessions"].append(item)
    return doc


def check(d):
    require(d["format"]==1 and d["script"]==digest(Path(__file__).read_bytes())
            and d["helpers"]==[digest(Path(m.__file__).read_bytes()) for m in (lang,edits)]
            and d["inputs"]==lang.inputs() and d["source"]==lang.SOURCE_SHA and d["debug"]==list(DEBUG)
            and d["edits"]==[digest(s.encode()) for s in versions().values()],"version or flags")
    with TemporaryDirectory() as name:
        require(fixture(Path(name)/"src")==d["fixture"],"fixture drift")
    require(set(d["products"])=={"7","8","9"} and
            all(set(v)==set(CASES) for v in d["products"].values()),"versions")
    for case,(_,value,strict) in CASES.items():
        rows=[d["products"][str(k)][case] for k in (7,8,9)]
        require(all(r["result"]==f"{value} {int(strict)} {k*6} igcc" for r,k in zip(rows,(7,8,9)))
                and all(len({r[x] for r in rows})==n for x,n in (("binary",3),("obj",3),("deps",1))),
                "stale object or dependencies")
    batches=[list(CASES)[i:i+BATCH] for i in range(0,len(CASES),BATCH)]
    require([t["cases"] for t in d["sessions"]]==batches,"batch list")
    for item in d["sessions"]:
        names=item["cases"]
        report=item["report"]
        require(report["interactive"] and report["mode"]=="edit" and report["version"]==VERSION
                and report["check"] and report["jobs"]==2 and len(report["steps"])==len(item["steps"])==2,
                "session")
        for i,step in enumerate(report["steps"]):
            products={n:d["products"][str(i+8)][n] for n in names}
            expected=Counter(v["obj"] for n,v in products.items() if n!="long-option")
            count=sum(expected.values())
            require(item["steps"][i]["products"]==edits.fingerprint(products)
                    and 0<step["ns"]<=item["steps"][i]["ns"] and step["status"]==0
                    and step["served"]==step["verified"]==count and step["launched"]==len(names)
                    and step["reused"]==count*i and step["direct"]==len(names)-count,
                    ("dialect check",names,step["results"]))
            require(Counter(e["object"] for e in step["events"])==expected and
                    all(e["result"]=="shared" and e["mode"]=="single" and e["check_ns"]>0
                        for e in step["events"]),"different objects")
    print(len(DIALECTS),"standard spellings,",len(CASES),"programs, 62 checked edits, 2 forwarded")


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("output",type=Path)
    opts=cli.parse_args()
    require(not opts.output.exists(),"old output")
    with TemporaryDirectory() as temp:
        report=run(Path(temp).resolve())
    with opts.output.open("xb") as out:
        out.write(gzip.compress((json.dumps(report,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
    check(report)
