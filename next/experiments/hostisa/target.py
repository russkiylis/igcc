#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep the compiler's host ISA separate from the user's generated code."""
from argparse import ArgumentParser
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from time_isa import SIDES,images,supported,measure,HERE,save,digest,require,scripts

DIALECTS=[base+std for base in ("c++","gnu++") for std in
          ("98","03","0x","11","1y","14","1z","17","2a","20","2b","23","2c","26")]
TARGETS={"default":[],"base":["-march=x86-64"],"v3":["-march=x86-64-v3"],
         "without-avx":["-march=x86-64-v3","-mno-avx"]}
TEXT=b"""extern "C" void add(float * __restrict z, const float * __restrict x, const float * __restrict y) {
    for (int i=0; i<1024; ++i) z[i]=x[i]+y[i];
}
int main() {
    float x[1024],y[1024],z[1024];
    for (int i=0; i<1024; ++i) { x[i]=i; y[i]=1024-i; }
    add(z,x,y);
    for (int i=0; i<1024; ++i) if (z[i]!=1024) return 1;
    return 0;
}
"""


def checked(cmd,root):
    p=subprocess.run(cmd,cwd=root,capture_output=True,timeout=30)
    require(not p.returncode and not p.stderr,("control run",p.returncode,p.stderr[:160]))
    return p.stdout


def run(root,o):
    supported(o)
    (root/"work.cpp").write_bytes(TEXT)
    doc=dict(format=1,script=digest(Path(__file__).read_bytes()),helpers=scripts(),
             program=digest(TEXT),compiler={},results={})
    for n,(name,image) in enumerate(images(o).items()):
        tool=measure.driver(root,"x"+str(n),image)
        doc["compiler"][name]=measure.compiler(tool)
        values=doc["results"][name]={}
        for target,flags in TARGETS.items():
            outputs={}
            for version in DIALECTS:
                raw=checked([tool,*flags,"-std="+version,"-x","c++","-E","-dM","/dev/null"],root)
                keys={line.split()[1] for line in raw.splitlines() if line.startswith(b"#define ")}
                require({b"__cplusplus",b"__GNUC__",b"__x86_64__"}<=keys,"control macros")
                require((b"__AVX2__" in keys)==(target=="v3"),"unexpected AVX2 macro")
                outputs[version]=digest(raw)
            checked([tool,*flags,"-std=c++17","-O3","-g0","-MD","-MF","sample.d",
                     "-c","work.cpp","-o","sample.o"],root)
            checked([tool,"sample.o","-o","probe"],root)
            checked(["./probe"],root)
            values[target]=dict(macros=outputs,flags=flags,status=0,products={
                f:digest((root/f).read_bytes()) for f in ("sample.o","sample.d","probe")})
        require(values==doc["results"]["generic"],"different compilation target")
        print(name,"checked",len(TARGETS)*len(DIALECTS),"macro listings and",len(TARGETS),"programs")
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for k in ("work","plain","v3","output"):
        p.add_argument(k,type=Path)
    o=p.parse_args()
    require(not o.output.exists(),"new report required")
    with TemporaryDirectory() as tmp:
        result=run(Path(tmp).resolve(),o)
    save(o.output,result)
