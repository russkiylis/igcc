#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check comment length changes with line-sensitive diagnostics and real DWARF."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory

import subset
from common import Parser,REFERENCE,digest,initial,input_id,job,require,save

LEVELS=(("-std=c++98","-O0","-g0"),("-std=c++20","-O0","-g"),
        ("-std=c++23","-O1","-g1","-gdwarf-4"),("-std=c++26","-Og","-g2","-gdwarf-5"))
LEFT="// Copyright (C) 2000 A"
RIGHT="// Copyright (C) 2026 An owner with a longer line"
CASES=(
    ("one",LEFT,LEFT,0),
    ("new_source",RIGHT,LEFT,0),
    ("new_header",LEFT,RIGHT,0),
    ("both",RIGHT,RIGHT,0),
    ("path",RIGHT,RIGHT,0),
    ("renumber",RIGHT,RIGHT,0),
    ("redefine_with_a_longer_identifier",RIGHT,RIGHT,0),
    ("r",LEFT,RIGHT,0),
    ("edge"+"x"*55,RIGHT,LEFT,0),
    ("warning_after_guard",RIGHT,RIGHT,0),
    ("error_after_guard",RIGHT,RIGHT,1),
    ("missing_line","",RIGHT,125),
    ("unexpected_line",RIGHT,RIGHT+"\n",125),
    ("plain_comment","// Another line",RIGHT,125),
    ("inside",RIGHT,"// New prefix",125),
    ("right_slash",LEFT+"\\",RIGHT,125),
    ("question",RIGHT,LEFT+"?",125),
    ("whitespace",LEFT,RIGHT+" ",125),
    ("nonascii",RIGHT,"// Copyright (C) café",125),
    ("tab",LEFT+"\t",RIGHT,125),
    ("long",RIGHT,"// Copyright (C) "+"x"*83,125),
    ("same_one",LEFT,LEFT,0),
    ("one",LEFT,LEFT,0),
)
REDEFINITIONS={"redefine_with_a_longer_identifier","r","edge"+"x"*55}
NOTES=REDEFINITIONS|{"warning_after_guard"}


def create(root,suffix):
    (root/"common.h").write_text("#pragma once\nstruct N { int n; };\n")
    for key,first,second,_ in CASES:
        guard=key.upper()+"_P_H"
        stem=key+suffix
        header=second+"\n// fixed\n\n#ifndef "+guard+"\n#define "+guard+"\n\n"
        header+='#include "common.h"\n'
        header+="#ifndef "+guard+"\n#error missing guard\n#endif\n"
        header+="const char *f_"+key+"=__FILE__;\n"
        header+="int header_"+key+"(N x) {return x.n+__LINE__+__INCLUDE_LEVEL__;}\n"
        if key=="warning_after_guard":
            header+="#warning custom_notice\n"
        if key in REDEFINITIONS:
            header+="#define "+guard+" 42\n"
        if key=="error_after_guard":
            header+="int incorrect() {return missing_name;}\n"
        if key=="path":
            header+='#include "one'+suffix+'"\nint invoke(N x) { return header_one(x); }\n'
        header+="#endif\n"
        (root/stem).write_text(header,encoding="utf-8")
        body=first+'\n// same\n\n#include "'+stem+'"\n#include "'+stem+'"\n'
        if key=="renumber":
            body+='#line 863 "alternate.cc"\n'
        if key not in ("one","path"):
            body+="#ifdef ONE_P_H\n#error previous name\n#endif\n"
        body+="int exercise_"+key+"(N x) {return header_"+key+"(x)+__LINE__+__COUNTER__;}\n"
        body+="const char *name_"+key+"[]={__FILE__,__BASE_FILE__,__builtin_FILE()};\n"
        (root/(key+".cpp")).write_text(body,encoding="utf-8")
    return {p.name:input_id(p) for p in root.iterdir()}


def run(root,driver,flags,suffix):
    root.mkdir()
    record=dict(flags=flags,suffix=suffix,sources=create(root,suffix),rows=[])
    jobs={k:job(root,root/(k+".cpp"),flags) for k,*_ in CASES}
    with Parser(jobs["one"],driver) as parent:
        require(not parent.prefix_diagnostics,"unexpected prefix diagnostic")
        for k,_,_,status in CASES:
            j=jobs[k]
            result=parent.sibling(j.source)
            require(result.status==status,(flags,suffix,k,result.status,result.diagnostics[-380:]))
            row=dict(name=k,shared=result.signatures())
            if status==125:
                require(result.obj is result.deps is None and b"igcc-resume:" in result.diagnostics,
                        "refusal with outputs")
            else:
                regular=j.direct(driver)
                reference=j.direct(REFERENCE)
                require(bool(result.diagnostics)==(status==1 or k in NOTES),"messages")
                try:
                    result.check(regular)
                    result.check(reference)
                except ValueError:
                    print("mismatch",flags,k,flush=True)
                    raise
                row.update(ordinary=regular.signatures(),exp2=reference.signatures())
            record["rows"].append(row)
    return record


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("driver",type=Path)
    p.add_argument("output",type=Path)
    opt=p.parse_args()
    tool=opt.driver.resolve()
    doc=initial(tool,__file__)
    doc.update(cases=[],subset=input_id(Path(subset.__file__)))
    with TemporaryDirectory() as name:
        for flags in LEVELS:
            for ending in (".h","_p.h"):
                r=run(Path(name).resolve()/str(len(doc["cases"])),tool,flags,ending)
                doc["cases"].append(r)
                print(ending,*flags,len(r["rows"]),"checks",flush=True)
    save(doc,opt.output)
