#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare real object/dependency/diagnostic bytes after switching private-header guards."""
from argparse import ArgumentParser
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from common import Parser,REFERENCE,initial,job,require,save

LEVELS=(
    ("-O0","-g0"),("-O0","-g"),("-Og","-ggdb"),("-O2","-gdwarf-5"),
    ("-O1","-gdwarf-4","-g1"),("-O0","-g2","-g0"),
)
STEPS=(
    ("a",0),("long_component",0),("z",0),("repeat",0),("reopen",0),
    ("includes_a",0),("warn",0),("broken",1),("long_component",0),
    ("missing",125),("linked",125),("wrong_source",125),("wrong_header",125),
    ("different",125),("same_guard",125),("wrong_define",125),("no_guard",125),
    ("stamp",125),("date",125),("time",125),("stamp_cpp",125),
    ("a",0),("z",0),
)
# 'a' is the initial source. Its guard may not affect common preprocessing.
# Any previous observation of the new guard is a reason to refuse too.
DANGERS={
    "old_if":("#if defined(A_P_H)\nint old_was_seen;\n#endif\n",()),
    "new_if":("#ifdef LONG_COMPONENT_P_H\nint new_was_seen;\n#endif\n",()),
    "old_ifndef":("#ifndef A_P_H\nint missing_guard;\n#endif\n",()),
    "new_definition":("#define LONG_COMPONENT_P_H\n",()),
    "before_command":("",("-DLONG_COMPONENT_P_H",)),
    "waiting_old":("#define WAITING A_P_H\n",()),
    "waiting_new":("#define WAITING LONG_COMPONENT_P_H\n",()),
    "paste_old":("#define JOIN(a,b) a##b\nJOIN(A,_P_H)\n",()),
    "push_old":('#pragma push_macro("A_P_H")\n',()),
    "base_file":("const char *base_name=__BASE_FILE__;\n",()),
}
STABLE="""#pragma once
template<int N> struct Value { int value=N; };
inline int twice(int i) { return i+i; }
"""


def make(root,suffix,extra=""):
    root.mkdir()
    (root/"common.h").write_text(STABLE+extra)
    (root/"different.h").write_text(STABLE)
    for i,name in enumerate(dict.fromkeys(n for n,_ in STEPS)):
        file=root/(name+suffix)
        guard=name.upper()+"_P_H" if name!="same_guard" else "A_P_H"
        banner="// common\n" if name!="wrong_header" else "// changed\n"
        include="common.h" if name!="different" else "different.h"
        test=guard if name!="wrong_define" else "OTHER_P_H"
        opening=f"#ifndef {guard}\n#define {test}\n\n"
        if name=="no_guard":
            opening="#pragma once\n"
        text=banner+opening+'#include "'+include+'"\n'
        if name=="reopen":
            text+="#ifdef ALREADY\n#define REENTERED 1\n#else\n#define ALREADY\n"
        text+=f"""
#ifndef {guard}
#error wrong_guard
#endif
struct Entry_{name} {{ Value<{i}> field; }};
inline int val_{name}() {{ return {i}+__LINE__; }}
const char *hdr_{name}[]={{__FILE__,__FILE_NAME__,__BASE_FILE__,__builtin_FILE()}};
int level_{name}=__INCLUDE_LEVEL__+__COUNTER__;
"""
        if name=="reopen":
            text+="#endif\n"
        if name=="includes_a":
            text+=f'#include "a{suffix}"\nint previous(){{return val_a();}}\n'
        if name in ("stamp","date","time"):
            macro={"stamp":"__TIMESTAMP__","date":"__DATE__","time":"__TIME__"}[name]
            text+="const char *now="+macro+";\n"
        if name=="warn":
            text+="#warning header_warning\n"
        if name=="broken":
            text+="int bad(){return missing_member;}\n"
        if name!="no_guard":
            text+="#endif\n"
        if name=="linked":
            file.symlink_to("a"+suffix)
        elif name!="missing":
            file.write_text(text)
            stamp=1680000000+i*86400
            os.utime(file,(stamp,stamp))
        source=root/(name+".cpp")
        first=f'#include "{file.name}"\n'
        body=("// changed\n" if name=="wrong_source" else "// source\n")+first
        if name=="repeat":
            body+=first
        if name=="reopen":
            body+=f"#undef {guard}\n"+first+"#if !REENTERED\n#error did_not_reopen\n#endif\n"
        if name not in ("a","includes_a"):
            body+="#ifdef A_P_H\n#error stale_original_guard\n#endif\n"
        body+=f"""
#ifndef {guard}
#error missing_after_header
#endif
int use_{name}() {{ return twice(val_{name}())+__LINE__+__COUNTER__; }}
const char *main_{name}[]={{__FILE__,__FILE_NAME__,__BASE_FILE__,__builtin_FILE()}};
"""
        if name=="stamp_cpp":
            body+="const char *then=__TIMESTAMP__;\n"
        source.write_text(body)
        stamp=1650000000+i*3600
        os.utime(source,(stamp,stamp))


def run(root,suffix,flags,tool,danger=None):
    extra,more=DANGERS.get(danger,("",()))
    make(root,suffix,extra)
    commands={name:job(root,root/(name+".cpp"),("-std=c++20",*flags,*more)) for name,_ in STEPS}
    series=[]
    with Parser(commands["a"],tool) as parent:
        require(not parent.prefix_diagnostics,"unexpected common diagnostics")
        steps=STEPS if not danger else (("long_component",125),("a",125 if danger=="base_file" else 0))
        for name,expected in steps:
            ordinary=commands[name]
            result=parent.sibling(ordinary.source)
            require(result.status==expected,
                    f"{flags} {suffix} {danger} {name} expected {expected}, got {result.status} {result.diagnostics[-250:]}")
            row=dict(name=name,shared=result.signatures())
            if expected==125:
                require(result.obj is result.deps is None and b"igcc-resume:" in result.diagnostics,
                        "side effect on refusal")
            else:
                direct=ordinary.direct(tool)
                reference=ordinary.direct(REFERENCE)
                result.check(direct)
                direct.check(reference)
                if expected==0:
                    result.success()
                    require((name=="warn")==bool(result.diagnostics),"warning handling")
                    for p in (ordinary.source,root/(name+suffix)):
                        require(bytes(p) in result.obj and bytes(p) in result.deps,"file identity")
                else:
                    require(result.obj is None and b"missing_member" in result.diagnostics,"bad error")
                row.update(direct=direct.signatures(),exp2=reference.signatures())
            series.append(row)
    return series


def trial(root,tool):
    doc=initial(tool,__file__)
    doc.update(cases=[],refusals={})
    for i,flags in enumerate(LEVELS):
        for suffix in (".h","_p.h"):
            results=run(root/(str(i)+suffix),suffix,flags,tool)
            doc["cases"].append(dict(suffix=suffix,flags=flags,results=results))
            print(suffix,flags,len(results),"requests",flush=True)
    for danger in DANGERS:
        rows=run(root/danger,"_p.h",LEVELS[1],tool,danger)
        doc["refusals"][danger]=rows
        print(danger,"refused, checked original request",flush=True)
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("tool",type=Path)
    cli.add_argument("report",type=Path)
    args=cli.parse_args()
    require(not args.report.exists(),"existing output")
    with TemporaryDirectory() as d:
        doc=trial(Path(d).resolve(),args.tool.resolve())
    save(doc,args.report)
