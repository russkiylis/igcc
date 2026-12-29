#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Execute fixed boundary cases. The right-hand call has an observable side effect."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory

from change import (TOOL,Snapshot,candidates,build,traces,inputs,generate,
                    base,sites,require,digest,correct)

# All signed minimum subtractions in these fixtures have defined wrapping semantics.
TESTS={
    "positive":("int",4,"long long","5LL",""),
    "negative":("int",-7,"long long","-6LL",""),
    "int_max":("int",2147483647,"long long","2147483648LL",""),
    "unsigned_input":("unsigned int",4294967295,"long long","4294967296LL",""),
    "wrap":("int",4,"long long","5LL","-fwrapv"),
    "wrap_min":("int",0,"long long","(-9223372036854775807LL - 1)","-fwrapv"),
    "unsigned":("unsigned int",4,"unsigned long long","5ULL",""),
    "unsigned_zero":("unsigned int",0,"unsigned long long","0ULL",""),
}


def program(t):
    left,x,right,value,flag=t
    return f"""int countCalls = 0;

{right} count() noexcept
{{
    countCalls++;
    return {value};
}}

int test({left} i)
{{
    if (i < count() - 1)
        return 27;
    return 13;
}}

int main()
{{
    int result = test({x});
    return countCalls == 1 ? result : 42;
}}
""".encode()


def case(folder,key,plugin):
    t=TESTS[key]
    body=program(t)
    flags=["-std=c++20","-g0","-O0"]+([t[-1]] if t[-1] else [])
    j=base.Job(folder,folder/"test.cpp",folder,flags,0)
    j.write(body)
    first=j.direct(TOOL).success()
    sess=Snapshot(folder,j,plugin,body)
    try:
        out,info=sess.initial()
        out.check(first)
        _,_,selected=candidates(sess)
        e,index=next((e,i) for e,i in selected if e.line==11)
        row=correct.sample(sess,traces(folder),key,e,index,body,first,True)
        marker=folder/"subtraction"
        row["collapse"]=marker.exists()
        if marker.exists():
            require(marker.read_text()=="integer-call-compare\n","incorrect side condition")
        print(key,"fold",row["collapse"],flush=True)
        sess.parent.close()
        return dict(source=digest(body),flags=flags,functions=info["functions"],base=first.signatures(),
                    sites=[row])
    except BaseException:
        sess.parent.close(force=True)
        raise


def execute(root):
    plugin=build(root,generate())
    d=dict(format=1,mode="edges",inputs=inputs(),compiler=sites.compiler(TOOL),
           script=digest(Path(__file__).read_bytes()),plugin=digest(plugin.read_bytes()),cases={})
    for key in TESTS:
        with TemporaryDirectory(dir=root) as tmp:
            d["cases"][key]=case(Path(tmp),key,plugin)
    return d


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("out",type=Path)
    opts=cli.parse_args()
    require(not opts.out.exists(),"new report required")
    with TemporaryDirectory() as temp:
        sites.save(opts.out,execute(Path(temp).resolve()))
