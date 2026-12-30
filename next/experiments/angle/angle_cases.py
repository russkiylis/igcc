#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Request sibling source files from the actual staged lexer and compare fresh builds."""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import angle_build as a
sys.path.insert(0,str(a.HERE.parent/"guarded"))
import common as g

LEVELS=(("-std=c++11","-O0","-g0"),("-std=c++14","-O1","-g1"),
        ("-std=c++17","-O0","-g"),("-std=c++20","-Og","-ggdb"),
        ("-std=gnu++20","-O0","-g","-fPIC"),("-std=c++23","-O2","-gdwarf-5"),
        ("-std=c++26","-O0","-gdwarf-4"),("-std=gnu++98","-O0","-g"))
FORMS=((".h","Value"),(".h","Module/Private/value-1.hpp"))
STEPS=(("a",0),("lengthy_component",0),("repeat",0),("also_a",0),("warn",0),
       ("broken",1),("lengthy_component",0),("symlink",125),("missing",125),
       ("wrong_name",125),("private_suffix",125),("changed",125),("different",125),("quoted",125),
       ("rename",125),("macro",125),("date",125),("time",125),("stamp",125),
       ("stamp_cpp",125),("a",0),("lengthy_component",0))
SPECIAL={
    "base":("const char *here=__BASE_FILE__;\n",125),
    "counter":("int sequence=__COUNTER__;\n",0),
    "file":("const char *here=__FILE__;\n",0),
    "has_include":('#if __has_include(<Absent>)\n#error Unexpected file\n#endif\n',0),
}
COMMON="""#pragma once
template<int N> struct V { int get() const { return N; } };
inline int f(int v) { return v+__LINE__; }
"""


def setup(root,form,flags,extra):
    suffix,include=form
    root.mkdir()
    header=root/"include"/include
    header.parent.mkdir(parents=True)
    header.write_text(COMMON+extra)
    # Identical definitions in a different header still require a different dependency.
    (root/"include/Other").write_text(COMMON+extra)
    (root/"include/Alias").symlink_to(include)
    # The wrong lookup order would reach this file in the source directory.
    shadow=root/include
    shadow.parent.mkdir(parents=True,exist_ok=True)
    shadow.write_text('#error Local shadow\n')
    jobs={}
    for i,name in enumerate(dict.fromkeys(n for n,_ in STEPS)):
        key="a" if name=="wrong_name" else name
        leaf=name+("_p.h" if name=="private_suffix" else suffix)
        directive=f"<{include}>"
        directive={"quoted":f'"{include}"',"different":"<Other>","rename":"<Alias>",
                   "macro":"HEADER"}.get(name,directive)
        opening="// banner\n#pragma once\n\n#include "+directive+"\n"
        if name=="changed":
            opening=opening.replace("banner","Banner")
        body=f"""
struct Record_{name} {{ V<{i}> member; }};
inline int get_{name}() {{ return f({i})+__LINE__; }}
const char *names_{name}[]={{__FILE__,__FILE_NAME__,__BASE_FILE__,__builtin_FILE()}};
int seq_{name}=__COUNTER__+__INCLUDE_LEVEL__;
"""
        if name=="also_a":
            body+=f'#include "a{suffix}"\nint again(){{return get_a();}}\n'
        if name=="warn":
            body+="#warning private_warning\n"
        if name=="broken":
            body+="int broken_function(){return no_such_symbol;}\n"
        if name in ("date","time","stamp"):
            macro={"date":"__DATE__","time":"__TIME__","stamp":"__TIMESTAMP__"}[name]
            body+="const char *stamp="+macro+";\n"
        path=root/leaf
        if name=="symlink":
            path.symlink_to("a"+suffix)
        elif name!="missing":
            path.write_text(opening+body)
            os.utime(path,(1680000000+i*86400,)*2)
        source=root/(name+".cpp")
        first=f'#include "{leaf if name=="private_suffix" else key+suffix}"\n'
        text="// source\n"+first
        if name=="repeat":
            text+=first
        if name=="stamp_cpp":
            text+="const char *stamp_cpp=__TIMESTAMP__;\n"
        text+=f"""
int run_{name}(){{return get_{key}()+__LINE__+__COUNTER__;}}
const char *sources_{name}[]={{__FILE__,__FILE_NAME__,__BASE_FILE__,__builtin_FILE()}};
int depth_{name}=__INCLUDE_LEVEL__;
"""
        source.write_text(text)
        os.utime(source,(1650000000+i*3600,)*2)
        jobs[name]=g.job(root,source,(*flags,"-I",str(root/"include"),"-DHEADER=<Other>"))
    return jobs,header


def plan():
    return [(flags,form,None) for flags in LEVELS for form in FORMS]+[
        (LEVELS[4],form,key) for key in SPECIAL for form in FORMS]


def requests(key):
    if key is None:
        return STEPS
    return (("lengthy_component",SPECIAL[key][1]),("a",SPECIAL[key][1]))


def run(args):
    root,tool,flags,form,key=args
    jobs,header=setup(root,form,flags,SPECIAL[key][0] if key else "")
    rows=[]
    with g.Parser(jobs["a"],tool) as parent:
        a.need(not parent.prefix_diagnostics,"unexpected prefix diagnostic")
        for name,status in requests(key):
            job=jobs[name]
            candidate=parent.sibling(job.source)
            info=(flags,form,key,name,candidate.status,candidate.diagnostics[-180:])
            a.need(candidate.status==status,info)
            row=dict(name=name,trial=candidate.signatures())
            if status==125:
                a.need(candidate.obj is candidate.deps is None and b"igcc-resume:" in candidate.diagnostics,
                       "side effects on refusal")
            else:
                ordinary=job.direct(tool)
                reference=job.direct(g.REFERENCE)
                candidate.check(ordinary)
                ordinary.check(reference)
                row.update(ordinary=ordinary.signatures(),reference=reference.signatures())
                if status==0:
                    candidate.success()
                    a.need((name=="warn")==bool(candidate.diagnostics),"lost warning")
                    for file in (header,job.source,root/(name+form[0])):
                        a.need(bytes(file) in candidate.deps,"dependency identity")
            rows.append(row)
    return dict(flags=flags,form=form,special=key,results=rows)


def collect(root,native,workers):
    engine=root/"engine"
    runtime=a.runtime(engine,native)
    tool=engine/"nested"
    doc=g.initial(tool,__file__)
    doc.update(runtime=runtime,workers=workers)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        doc["cases"]=list(pool.map(run,[(root/str(i),tool,*item) for i,item in enumerate(plan())]))
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("native",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("-j",type=int,default=2,choices=range(1,13))
    opt=p.parse_args()
    a.need(not opt.output.exists(),"new report")
    with TemporaryDirectory() as temp:
        data=collect(Path(temp).resolve(),opt.native,opt.j)
    g.save(data,opt.output)
    print(sum(len(c["results"]) for c in data["cases"]),"requests")
