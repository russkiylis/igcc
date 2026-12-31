# SPDX-License-Identifier: GPL-3.0-or-later
"""A fixed CMake fixture. Ninja schedules every compile, archive and link."""
from collections import Counter
from pathlib import Path
import json
import re
import shlex
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent/"featureparallel"),str(HERE.parents[2]/"launch")]
import jobs as j
import routes
from jobs import canonical, digest, m, need, read

DB = Path("compile_commands.json")
ARCHIVE = Path("libcommands.a")
APP = Path("app")
PROBE = Path("probe.o")
NINJA_LOG = Path(".ninja_log")


def run(env,args):
    result = subprocess.run(args,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=900)
    need(not result.returncode, ("failed",Path(args[0]).name,result.returncode,
                                 result.stderr[-600:],result.stdout[-600:]))
    return result.stdout


def safe(value):
    value = str(value)
    need(re.fullmatch(r"[a-zA-Z0-9_+./=-]+",value),"unsupported path or option")
    return value


def configure(base,sources,launcher,fixture,*,smoke=False):
    """All sources are already present. No Qt package logic or generator can edit them."""
    fixture.mkdir(mode=0o700)
    inputs = "\n  ".join(map(safe,sources))
    flags = " ".join(map(safe,base.flags))
    libraries = ("commands" if smoke else
                 "-Wl,--whole-archive commands -Wl,--no-whole-archive Qt6Gui Qt6Core")
    probe = safe(PROBE.resolve())
    (fixture/"CMakeLists.txt").write_text(f"""cmake_minimum_required(VERSION 3.20)
project(igcc_ninja_fixture LANGUAGES CXX)
add_library(commands STATIC
  {inputs})
target_compile_options(commands PRIVATE {flags})
set_property(TARGET commands PROPERTY CXX_COMPILER_LAUNCHER {safe(launcher)})
set_source_files_properties({probe} PROPERTIES EXTERNAL_OBJECT TRUE)
add_executable(app {probe})
set_property(TARGET app PROPERTY LINKER_LANGUAGE CXX)
target_link_libraries(app PRIVATE {libraries})
""" + ("" if smoke else "target_link_options(app PRIVATE -fuse-ld=mold)\n"))
    run(base.tool.env,["cmake","-G","Ninja","-S",fixture,"-B",Path.cwd(),
                       "-DCMAKE_CXX_COMPILER="+safe(base.tool.ref),"-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
                       "-DCMAKE_CXX_FLAGS=","-DCMAKE_OSX_SYSROOT="])


def depfile(obj):
    return Path(str(obj)+".d")


class Plan(j.Plan):
    def __init__(self,base,sources,launcher):
        super().__init__(base)
        self.outputs = {}
        for row in json.loads(read(DB)[0]):
            src = Path(row["file"])
            args = shlex.split(row["command"])
            target = Path(args[-3])
            need(row["directory"]==str(Path.cwd()) and src in sources and src not in self.outputs
                 and routes.OBJECT.fullmatch(str(target)) and target.name==src.name+".o"
                 and ".." not in target.parts and str(target)==args[-3]
                 and Path(row.get("output",target)).absolute()==target.absolute()
                 and args==[str(base.tool.ref),*base.flags,"-o",str(target),"-c",str(src)],
                 ("unexpected CMake command",src.name))
            self.outputs[src] = target
        need(len(set(self.outputs.values()))==len(sources)==len(self.outputs),
             "incomplete or ambiguous commands")
        # Check the dependency flags CMake omits from its database, too.
        expected = Counter(tuple([str(launcher),*self.command(src,False)]) for src in sources)
        lines = run(base.tool.env,["ninja","-t","commands","app"]).decode().splitlines()
        actual = Counter(tuple(shlex.split(line)) for line in lines if line.startswith(str(launcher)+" "))
        need(actual==expected, "different Ninja command lines")
        self.keys = {routes.signature(str(Path.cwd()),self.command(s,False),self.tool.env):s
                     for s in sources}
        need(len(self.keys)==len(sources),"duplicate launcher key")

    def command(self,src,trace):
        obj = self.outputs[src]
        driver = self.tool.trial if trace else self.tool.ref
        return [str(driver),*self.flags,"-MD","-MT",str(obj),"-MF",str(depfile(obj)),
                "-o",str(obj),"-c",str(src)]

    def binding(self,sources):
        return digest(canonical({s.name:[m.slots.action(self,s),self.env(s,True)] for s in sources}))

    def target(self,src,raw,*,restore):
        label = str(self.outputs[src]).encode()+b": "
        old,new = (j.PREFIX,label) if restore else (label,j.PREFIX)
        need(raw.startswith(old),"wrong Ninja depfile target")
        result = new+raw[len(old):]
        need(m.dependencies(raw if restore else result)[0].resolve()==src.resolve(),
             "wrong Ninja depfile source")
        return result


def ninja(test,jobs,env=None):
    return run(env or test.tool.env,["ninja","-j",str(jobs),"-d","keepdepfile","app"])


def check_edges(test,before):
    after = read(NINJA_LOG)[0]
    need(after.startswith(before),"unexpected Ninja log rewrite")
    actual = []
    for line in after[len(before):].splitlines():
        if line.startswith(b"# ninja log"):
            continue
        start,end,_,name,_ = line.split(b"\t")
        need(0<=int(start)<=int(end),"bad Ninja timestamps")
        actual.append(name.decode())
    expected = [str(p) for p in (*test.outputs.values(),ARCHIVE,APP)]
    need(Counter(actual)==Counter(expected), ("wrong Ninja edges",len(actual)))
    return after


def inventory(test):
    paths = [ARCHIVE,APP]
    for obj in test.outputs.values():
        paths.extend((obj,depfile(obj)))
    state = {}
    for path in paths:
        info = path.lstat()
        need(path.is_file() and not path.is_symlink() and info.st_nlink==1,"invalid output")
        state[path] = (info.st_dev,info.st_ino,info.st_size,info.st_mode,info.st_mtime_ns,info.st_ctime_ns)
    return state


def compacted(before,after,outputs):
    """Ninja may rewrite .ninja_log on startup, keeping one row per output."""
    earlier,later = before.splitlines(),after.splitlines()
    need(earlier and later and earlier[0]==later[0] and earlier[0].startswith(b"# ninja log v")
         and before.endswith(b"\n") and after.endswith(b"\n"),"unexpected log header")

    def last(lines):
        result = {}
        for line in lines[1:]:
            start,end,stamp,name,key = line.split(b"\t")
            need(0<=int(start)<=int(end) and stamp.isdigit() and
                 re.fullmatch(rb"[0-9a-f]+",key),"invalid Ninja record")
            result[name] = line
        return result

    old,new = last(earlier),last(later)
    need(set(old)=={str(p).encode() for p in outputs},"unknown Ninja outputs")
    need(len(earlier)>len(later)==len(new)+1,"unexpected new records")
    need(new==old,"last Ninja records changed")


def check_noop(test,jobs,before):
    saved = inventory(test)
    response = ninja(test,jobs)
    need(response.strip()==b"ninja: no work to do.","second build was not a no-op")
    need(inventory(test)==saved,"outputs changed during no-op")
    after = read(NINJA_LOG)[0]
    if after!=before:
        compacted(before,after,(*test.outputs.values(),ARCHIVE,APP))


def graph(test):
    """Hash the ordered dependency paths, omitting only Ninja's volatile timestamps."""
    deps = {}
    text = run(test.tool.env,["ninja","-t","deps"]).decode().strip()
    for entry in text.split("\n\n"):
        head,*lines = entry.splitlines()
        name,count = head.split(": #deps ",1)
        paths = [line.strip() for line in lines]
        need("(VALID)" in head,"stale Ninja edge")
        need(len(paths)==int(count.split(",",1)[0]),"wrong dependency count")
        need(name not in deps,"duplicate Ninja edge")
        need(not any(".gch" in p for p in paths),"unexpected PCH")
        deps[name] = paths
    objects = set(map(str,test.outputs.values()))
    additional = set(deps)-objects
    need(objects<=set(deps),"missing Ninja output")
    if additional:
        # CMake can request a depfile from the linker as well. Validate the
        # exact output, its Ninja rule and both fixed link inputs. Hash the
        # entire extra record just like an ordinary object dependency list.
        need(additional=={str(APP)},"unknown extra dependency record")
        targets = run(test.tool.env,["ninja","-t","targets","all"]).decode().splitlines()
        need([line for line in targets if line.startswith("app: ")]==
             ["app: CXX_EXECUTABLE_LINKER__app_"],"unrecognized app link edge")
        paths = set(deps[str(APP)])
        for item in (PROBE,ARCHIVE):
            need(str(item) in paths or str(item.absolute()) in paths,"missing fixed link input")
    need(all(str(test.header) in deps[str(p)] for p in test.outputs.values()),"missing private header")
    need(all(str(s) in deps[str(p)] for s,p in test.outputs.items()),"wrong Ninja source")
    return digest(canonical(deps)),len(additional)


def verify_files(test,sources,where,*,save):
    """Compare all outputs by bytes outside the timer. A hit still owes a real .d file."""
    def check(path):
        raw = read(path,512<<20)[0]
        dst = where/path.name
        if save:
            with dst.open("xb") as stream:
                stream.write(raw)
        else:
            need(raw==read(dst,512<<20)[0], ("mismatched output",path.name))
        return raw

    ids = {}
    for src in sources:
        obj = test.outputs[src]
        raw = check(depfile(obj))
        need(test.target(src,test.target(src,raw,restore=False),restore=True)==raw,
             "incorrect target translation")
        ids[src.name] = [digest(check(obj)),digest(raw)]
    members = "".join(test.outputs[src].name+"\n" for src in sources).encode()
    j.linked.command(test.tool.env,["/usr/bin/ar","t",ARCHIVE],members)
    j.linked.command(test.tool.env,[APP.absolute()],b"event and state 1\n")
    deps,link_deps = graph(test)
    return dict(count=1,products=ids,deps=deps,link_deps=link_deps,members=digest(members),
                archive=digest(check(ARCHIVE)),app=digest(check(APP)))
