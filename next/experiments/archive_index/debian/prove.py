#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the package twice and use only the extracted binary on Debian."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import verify as v
from verify import HERE,need,sha,index

ENV=dict(PATH="/usr/bin:/bin",LC_ALL="C",HOME="/nonexistent",IGCC_CACHE="0",IGCC_PIPE="0",
         CCACHE_DISABLE="1",SOURCE_DATE_EPOCH="1798588800")
CMAKE="""cmake_minimum_required(VERSION 3.20)
project(ArchiveFixture LANGUAGES C CXX)
add_library(model STATIC c.c lib.cpp "folder with spaces/long_implementation.cpp")
add_executable(check main.cpp)
target_link_libraries(check PRIVATE model)
"""


def call(cwd,cmd,status=0):
    p=subprocess.run(cmd,cwd=cwd,capture_output=True,env=ENV,timeout=120,stdin=subprocess.DEVNULL)
    if p.returncode!=status:
        raise ValueError((cmd[0],p.returncode,p.stdout[-650:],p.stderr[-650:]))
    return p


def direct(tree,base):
    tree.mkdir()
    writer=base/v.BINPATH
    rule=base/v.SHARE/"create"
    file=tree/"lib.a"
    def obj(leaf,source,*flags):
        f=tree/(leaf+".cpp")
        f.write_text(source)
        call(tree,["g++-14",*flags,"-c",f.name,"-o",leaf+".o"])
        return leaf+".o"
    def match(*names):
        ref=tree/"stock.a"
        ref.unlink(missing_ok=True)
        call(tree,["ar","qc",ref,*names])
        call(tree,["ranlib",ref])
        need(ref.read_bytes()==file.read_bytes(),"GNU bytes")
    a=obj("one","int fn(){return 1;}")
    b=obj("long name for a second file","int var;")
    call(tree,[writer,"--native",file,a])
    match(a)
    call(tree,[rule,file,b],1)
    match(a)
    call(tree,["ar","qcsD",file,b])
    match(a,b)
    file.unlink()
    call(tree,[rule,file])
    match()
    file.unlink()
    (tree/"objects.rsp").write_text(a+' "'+b+'"\n')
    call(tree,[rule,file,"@objects.rsp"])
    match(a,b)
    file.unlink()
    plugin=obj("plugin","int second(){return 2;}","-flto")
    call(tree,[writer,"--native",file,plugin],125)
    need(not file.exists(),"partial library")
    p=call(tree,[rule,file,plugin])
    need(b"using GNU ar" in p.stderr,"lto routing")
    match(plugin)
    return ["append","empty","existing","lto","strict","response"]


def exercise(tree,base,tool):
    src,build=tree/"src",tree/"build"
    src.mkdir()
    (src/"CMakeLists.txt").write_text(CMAKE)
    (src/"c.c").write_text("int c_value(void){return 5;}\n")
    (src/"main.cpp").write_text("int value(); int main(){return value();}\n")
    (src/"lib.cpp").write_text('extern "C" int c_value(); int part(); int value(){return c_value()+part();}\n')
    path=src/"folder with spaces"/"long_implementation.cpp"
    path.parent.mkdir()
    settings=base/v.SHARE/"igcc-archive.cmake"
    data={}
    for mode in ("stock","strict","response","normal"):
        flags=["-G","Ninja","-DCMAKE_CXX_COMPILER="+str(tool),"-DCMAKE_C_COMPILER=/usr/bin/gcc-14",
               "-DCMAKE_AR=/usr/bin/ar","-DCMAKE_RANLIB=/usr/bin/ranlib","-DCMAKE_BUILD_TYPE=Debug"]
        if mode!="stock":
            flags+=["-DCMAKE_PROJECT_INCLUDE="+str(settings)]
        if mode=="strict":
            flags+=["-DIGCC_ARCHIVE_STRICT=ON"]
        if mode=="response":
            flags+=["-DCMAKE_NINJA_FORCE_RESPONSE_FILE=ON"]
        results=[]
        for n in (11,17,29):
            path.write_text("int part(){return "+str(n)+";}\n")
            if n==11:
                call(tree,["cmake","-S",src,"-B",build,*flags])
                commands=call(build,["ninja","-t","commands","libmodel.a"]).stdout.splitlines()[-1]
                need((b"igcc-archive/create" in commands)==(mode!="stock") and
                     (b"--native" in commands)==(mode=="strict") and
                     (b"/usr/bin/ranlib" in commands)==(mode=="stock"),"CMake rule")
                if mode=="response":
                    need(b"@" in commands,"response file missing")
            p=call(build,["ninja","-j2","check"])
            need(b"using GNU ar" not in p.stdout+p.stderr,"unexpected native fallback")
            call(build,[build/"check"],5+n)
            results.append(dict(lib=sha(build/"libmodel.a"),app=sha(build/"check")))
        data[mode]=results
        need(data["stock"]==results,("different archive or binary",mode))
        shutil.rmtree(build)
    shutil.rmtree(src)
    return data


def prove(root,folder,plain):
    dist=folder/"release"
    call(root,["bash",HERE/"build",dist])
    release=v.inspect(dist)
    call(root,["tar","-xJf",dist/v.SOURCE])
    source=root/v.TOP
    call(source,["sha256sum","--quiet","-c","SHA256SUMS"])
    out=root/"independent"
    call(source,["bash","next/experiments/archive_index/debian/build",out])
    second=v.inspect(out)
    for k in (v.DEB,v.SOURCE):
        need((dist/k).read_bytes()==(out/k).read_bytes(),"different rebuilt "+k)
    base=folder/"unpacked"
    call(root,["dpkg-deb","-x",dist/v.DEB,base])
    doc=dict(format=1,package=release,rebuilt=second["assets"],builds={},
             scripts={f:sha(HERE/f) for f in ("verify.py","prove.py")},direct=direct(root/"direct",base))
    tools={"gcc14":"/usr/bin/g++-14","gcc16":index.b.qt.qml.baseline(root,plain),"igcc16":"/usr/bin/ig++"}
    for k,tool in tools.items():
        doc["builds"][k]=exercise(root,base,tool)
        print(k,"verified",flush=True)
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for field in ("folder","plain","out"):
        cli.add_argument(field,type=Path)
    opt=cli.parse_args()
    need(os.geteuid()!=0 and not opt.out.exists(),"non-root job with new output")
    opt.folder.mkdir(mode=0o700)
    with TemporaryDirectory(dir=opt.folder.resolve()) as tmp:
        obj=prove(Path(tmp),opt.folder.resolve(),opt.plain.resolve())
    v.verify(obj)
    with opt.out.open("x") as f:
        f.write(json.dumps(obj,sort_keys=True,indent=2)+"\n")
