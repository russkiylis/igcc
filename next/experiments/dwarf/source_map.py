#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Link the actual trial objects and query their source paths, program counters and physical lines."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from probe import HERE, REF, ENV, SingleFile, need, digest, compiler, sections
from driver import Job

NAMES=("a","unrelated_source_23","z-z")
COMMON=b"""#pragma once
template<int N> struct Value { int a; int get() const {return a + N;} };
static const char common_path[] = __FILE__;
"""
SECOND=b"""#pragma once
static const char last_path[] = __FILE__;
"""
# Different standard modes, two directive versions and order-sensitive debug selectors.
CASES=(
    ("-std=c++98","-O0","-g"),
    ("-std=c++03","-O2","-gdwarf-4"),
    ("-std=c++11","-O0","-ggdb"),
    ("-std=c++14","-Og","-g2"),
    ("-std=gnu++17","-O2","-g1"),
    ("-std=c++20","-O0","-g","-gdwarf-4"),
    ("-std=c++23","-O3","-gdwarf-5"),
    ("-std=c++26","-O0","-gdwarf-4","-gdwarf-5","-g"),
    ("-std=gnu++20","-Og","-g0","-g"),
)
REFUSALS=(
    (("-O0","-g3"),False),
    (("-O0","-g3","-gdwarf-4"),False),
    (("-O0","-g","-gsplit-dwarf"),False),
    (("-O0","-g"),True),
)


def body(name,nested,number):
    header=(name+".h") if nested else "common.h"
    head=('#include "'+header+'"\n').encode()
    prefix=head+b'#include "last.h"\n'
    before=prefix+b"""extern "C" int puts(const char *);
static const char current[] = __FILE__;
static const char basename_[] = __FILE_NAME__;
static const char base[] = __BASE_FILE__;
"""
    if not nested:
        before+=b"static const char private_path[] = __FILE__;\n"
    # Use a global symbol with a stable spelling and compile with and without optimization.
    data=before+("""extern "C" __attribute__((noinline, used)) int locate(int n)
{
    volatile int saved = n;
    Value<%d> v = {saved};
    return v.get();
}
int main(int argc, char **)
{
    puts(common_path);
    puts(private_path);
    puts(last_path);
    puts(current);
    puts(basename_);
    puts(base);
    return locate(argc) != %d;
}
"""%(number,number+1)).encode()
    return data,len(head),len(prefix),before.count(b"\n")+1


def setup(root,nested,flags,base=False):
    (root/"common.h").write_bytes(COMMON+(b"static const char key[] = __BASE_FILE__;\n" if base else b""))
    (root/"last.h").write_bytes(SECOND)
    jobs=[]
    for i,name in enumerate(NAMES):
        if nested:
            (root/(name+".h")).write_bytes(b"""#pragma once
#include "common.h"
static const char private_path[] = __FILE__;
"""+("enum { private_num=%d };\n"%i).encode())
        data,cut,_,_=body(name,nested,i+6)
        source=root/(name+".cpp")
        job=Job(root,source,root,list(flags),cut,"CMakeFiles/exec.dir/"+source.name+".o")
        job.write(data)
        jobs.append(job)
    return jobs


def command(root,*args):
    p=subprocess.run(args,cwd=root,env=ENV,stdin=subprocess.DEVNULL,timeout=30,capture_output=True)
    need(not p.returncode and not p.stderr,("command",str(args[0]),p.returncode,p.stderr[-160:]))
    return p.stdout.decode()


def check_executable(job,trial,nested,start):
    root=job.cwd
    binary=root/"app"
    # The object on disk must still belong to the accelerated invocation.
    need(job.obj.read_bytes()==trial.obj and trial.deps and b".gch" not in trial.deps,
         "trial object or dependencies")
    command(root,REF,"-fuse-ld=mold",job.obj,"-o",binary)
    want=[root/"common.h",job.source.with_suffix(".h") if nested else job.source,
          root/"last.h",job.source,job.source.name,job.source]
    need(command(root,binary).splitlines()==list(map(str,want)),"stale path or macro")
    symbols=command(root,"nm","--defined-only",binary)
    # mold can localize an executable's non-exported definitions.
    matches=re.findall(r"^([0-9a-f]+) [Tt] locate$",symbols,flags=re.M)
    need(len(matches)==1,("locate symbol",[k for k in symbols.splitlines() if "locate" in k][:3]))
    address,=matches
    func,pos=command(root,"addr2line","-f","-e",binary,"0x"+address).splitlines()
    name,sep,line=pos.rpartition(":")
    need(func=="locate" and sep and name==str(job.source) and start<=int(line)<=start+5,
         ("incorrect program counter",job.source.name,func,pos))
    raw=command(root,"readelf","--wide","--debug-dump=info",job.obj)
    cu=raw.split("DW_TAG_compile_unit",1)[1]
    unit=cu.split("DW_AT_name",1)[1].splitlines()[0]
    need(unit.rstrip().endswith(" "+str(job.source)),"wrong compilation unit")
    version=int(re.search(r"\bVersion:\s+([0-9]+)",raw)[1])
    debug=sorted(k for k in sections(trial.obj) if k.startswith(".debug"))
    return dict(binary=digest(binary.read_bytes()),line=int(line),version=version,debug=debug,
                location=Path(name).name)


def check(job,trial,nested,value):
    data,_,_,line=body(job.source.stem,nested,value)
    need(job.source.read_bytes()==data and not trial.diagnostics and not trial.status,"invalid candidate")
    record=check_executable(job,trial,nested,line)
    reference=job.direct(REF).success()
    trial.check(reference)
    record.update(source=digest(data),trial=trial.signatures(),control=reference.signatures())
    return record


def run(root,engine):
    doc=dict(format=1,script=digest(Path(__file__).read_bytes()),reference=compiler(REF),
             compiler=compiler(engine/"cxx"),common=digest(COMMON),second=digest(SECOND),
             groups=[],refusals=[])
    for nested in (False,True):
        driver=engine/("nested" if nested else "cxx")
        for flags in CASES:
            jobs=setup(root,nested,flags)
            case=dict(nested=nested,flags=flags,files=[],updates=[])
            with SingleFile(jobs[0],driver) as parent:
                for i,j in enumerate(jobs):
                    # Direct compiles use separate temporary assemblies, so the parent
                    # can still reset its own assembly descriptor on the next request.
                    case["files"].append(check(j,parent.sibling(j.source),nested,6+i))
                if nested:
                    job=jobs[1]
                    _,_,pos,_=body(job.source.stem,nested,7)
                    need(parent.promote(job.source,pos)["status"]==0,"promotion")
                    for value in (19,3):
                        job.write(body(job.source.stem,nested,value)[0])
                        case["updates"].append(check(job,parent.edit(job.source),nested,value))
                    parent.leave()
                    case["updates"].append(check(jobs[2],parent.sibling(jobs[2].source),nested,8))
            doc["groups"].append(case)
            print("nested" if nested else "literal",*flags,len(case["files"])+len(case["updates"]),
                  "matched",flush=True)
        for flags,base in REFUSALS:
            jobs=setup(root,nested,flags,base)
            with SingleFile(jobs[0],driver) as parent:
                value=parent.sibling(jobs[-1].source)
                kind=b"cannot switch input" if base else b"unsupported assembly"
                need(value.status==125 and kind in value.diagnostics and not value.obj and not value.deps,
                     ("expected refusal",flags,base,value.status,value.diagnostics[-160:]))
            doc["refusals"].append(dict(flags=flags,base=base,nested=nested,trial=value.signatures()))
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("engine",type=Path)
    cli.add_argument("output",type=Path)
    args=cli.parse_args()
    need(not args.output.exists(),"old output")
    with TemporaryDirectory() as name:
        doc=run(Path(name).resolve(),args.engine.resolve(strict=True))
    with args.output.open("xb") as f:
        f.write(gzip.compress((json.dumps(doc,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
