#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure the actual rebuild of 47 Qt units, archive and linked consumer on a frozen tree."""
from argparse import ArgumentParser
from contextlib import chdir, contextmanager
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns as now

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"featurebatch"))
import measure_lookup as m
from measure_lookup import AFTER, Slots, canonical, configure, digest, native, need, read
from slots import wide

# This constant consumer is built once against the exact edited configuration.
# The changed InputEventCommand and all 46 other members are linked on both sides.
MAIN = br'''#include "inputeventcommand.h"
#include "changestatecommand.h"
#include <cstdio>
int main() {
    QEvent event(QEvent::Leave);
    QmlDesigner::InputEventCommand input(&event);
    QmlDesigner::ChangeStateCommand state(29);
    if (input.type() != QEvent::Leave || state.stateInstanceId() != 29)
        return 1;
    std::printf("event and state %d\n", input.count());
}
'''
SIDES = ("gcc","batch")
CHANGED = {"inputeventcommand.cpp","nodeinstanceserverinterface.cpp"}


def command(env,args,expected=b""):
    p = subprocess.run(args,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=240)
    need(p.returncode==0 and not p.stderr and p.stdout==expected,
         ("tool failed",Path(args[0]).name,p.returncode,p.stderr[:450]))


@contextmanager
def scratch(directory):
    """Preserve the completed measurement. Use only its five known scratch names."""
    paths = [Path(k) for k in ("file.o","file.d",*native.LOGS)]
    backup = {}
    active = False
    try:
        for path in paths:
            if path.exists() or path.is_symlink():
                st = path.lstat()
                need(path.is_file() and not path.is_symlink() and st.st_nlink==1 and
                     st.st_uid==os.getuid(),"nonprivate scratch")
                backup[path] = path.rename(directory/("old-"+path.name))
        active = True
        yield
    finally:
        # Restore every original even if a misbehaving tool left a directory.
        for path,old in backup.items():
            if path.is_dir() and not path.is_symlink():
                path.rename(directory/("unexpected-"+path.name))
            old.replace(path)
        # Only remove files we created, never a pre-existing directory or symlink.
        if active and len(backup) != len(paths) and all(not p.is_symlink() for p in paths):
            for path in paths:
                if path not in backup and path.is_file():
                    path.unlink()


def products(directory,sources,rows,edit_name=None):
    need(edit_name is None or sum(src.name==edit_name for src in sources)==1,"unknown changed object")
    ids={}
    for src in sources:
        base = directory/src.name
        obj = read(base.with_suffix(".o"),512<<20)[0]
        deps = read(base.with_suffix(".d"))[0]
        pair = wide.identity((0,b"",obj,deps))
        ref = rows[src.name]["reference"]
        need(ref == rows[src.name]["final"],"wrong control")
        if src.name == edit_name:
            need(pair["output"]!=ref["output"] and pair["deps"]==ref["deps"],
                 "expected one changed object with unchanged dependencies")
        else:
            need(pair == ref, ("wrong output or dependencies",src.name))
        ids[src.name] = pair
    return ids


def link(test,where,main,objects):
    archive = where/"libcommands.a"
    app = where/"app"
    env = test.tool.env
    command(env,["/usr/bin/ar","qcsD",archive,*objects])
    middle = now()
    command(env,[test.tool.ref,"-fuse-ld=mold",main,"-Wl,--whole-archive",archive,
                 "-Wl,--no-whole-archive","-lQt6Gui","-lQt6Core","-o",app])
    return middle,now(),archive,app


def validate_parent(prior,old):
    """Bind the action index and every seed field to the independently checked parent."""
    keys={"compile_ns","fill_ns","sequence","visits","rule","initial","initial_control"}
    ctx = prior["context"]
    rows = prior["rows"]
    names = set(ctx["actions"])
    info = prior["summary"]
    need(old.get("format")==1 and ctx==old["context"] and len(names)==47 and names==set(rows)==set(old["rows"])
         and set(ctx["actions"].values())==set(old["lookup"]) and len(old["lookup"])==47
         and all(type(k) is str and m.slots.HEX.fullmatch(k) for k in old["lookup"].values()),
         "wrong command set or lookup index")
    need(all(set(r)==keys and all(k in rows[n] and type(rows[n][k]) is type(v)
              and rows[n][k]==v for k,v in r.items()) for n,r in old["rows"].items()),
         "wrong seed evidence")
    expected={"candidate":41,"observed":3,"visit-count":3}
    need(info["clean"]==47 and info["decisions"]==expected and
         set(info["changed_products"])==CHANGED and not info["changed_deps"] and
         all(sum(r["decision"]==k for r in rows.values())==v for k,v in expected.items()),
         "wrong datestring cohort")


def execute(a,base,sources,side,root,main,prior,edit=None):
    directory = root/side
    directory.mkdir(mode=0o700)
    paths = [directory/src.with_suffix(".o").name for src in sources]
    need(len(set(paths))==len(paths)==47,"unexpected object list")
    start = now()
    if side=="batch":
        test,same,ctx = configure(a)
        cache = Slots(Path("slots"))
        old = cache.load()
        validate_parent(prior,old)
        expected_context = prior["context"]
        if edit:
            original = expected_context["sources"]
            need(original[edit["name"]]==edit["before"] and edit["after"]!=edit["before"]
                 and prior["rows"][edit["name"]]["decision"]!="candidate","unexpected body change")
            expected_context = dict(expected_context,sources={**original,edit["name"]:edit["after"]})
        need(ctx == expected_context and sources==same,"generation changed")
        need(digest(read(test.header)[0])==AFTER,"changed header")
        # A new generation is written separately. Never take a shortcut via the edit's known outputs.
        rebuilt = Slots(directory/"new",create=True)
        choices,_ = m.replay(cache,test,sources,old["lookup"],"shared",frozen=a.frozen)
    else:
        need(side=="gcc","unknown side")
        test,choices = base,(("gcc",None),)*len(sources)
    checked = now()
    decisions = {}
    for src,path,(reason,payload) in zip(sources,paths,choices,strict=True):
        test.clear()
        decisions[src.name] = reason
        if reason=="candidate":
            cache.restore(test,payload)
        else:
            status = wide.compile_one(test,src,side=="batch")
            need(status==(0,b""),("non-clean command",src.name,status[0]))
            if side=="batch":
                rebuilt.publish(test,src,wide.collect(test,status),False)
        test.output.rename(path)
        native.DEP.rename(path.with_suffix(".d"))
    compiled = now()
    middle,end,archive,app = link(test,directory,main,paths)
    # All checks and the run are outside the measured wall interval.
    expected = ("".join(p.name+"\n" for p in paths)).encode()
    command(test.tool.env,["/usr/bin/ar","t",archive],expected)
    outputs = products(directory,sources,prior["rows"],edit["name"] if edit else None)
    command(test.tool.env,[app],b"event and state 7\n" if edit else b"event and state 1\n")
    if side=="batch":
        need(decisions=={k:r["decision"] for k,r in prior["rows"].items()},"changed decision")
    changed = {"edited":outputs[edit["name"]]["output"]} if edit else {}
    return dict(**changed,setup_lookup_ns=checked-start,compile_restore_ns=compiled-checked,
                archive_ns=middle-compiled,link_ns=end-middle,total_ns=end-start,
                hits=sum(x=="candidate" for x in decisions.values()),
                products=digest(canonical(outputs)),members=digest(expected),
                archive=digest(read(archive,512<<20)[0]),app=digest(read(app,512<<20)[0]))


def validate(pair):
    need(set(pair)==set(SIDES),"missing side")
    for side,row in pair.items():
        keys=("setup_lookup_ns","compile_restore_ns","archive_ns","link_ns")
        need(all(type(row[k]) is int and row[k]>0 for k in (*keys,"total_ns")) and
             row["total_ns"]==sum(row[k] for k in keys),"bad timing")
        need(type(row["hits"]) is int and row["hits"]==(41 if side=="batch" else 0),"wrong hit count")
    for k in ("products","members","archive","app"):
        need(m.slots.HEX.fullmatch(pair["gcc"][k]) and pair["gcc"][k]==pair["batch"][k],
             "different "+k)
    if any("edited" in r for r in pair.values()):
        need(all(type(r.get("edited")) is str and m.slots.HEX.fullmatch(r["edited"])
                 for r in pair.values()) and pair["gcc"]["edited"]==pair["batch"]["edited"],
             "changed object disagreement")
    return pair["gcc"]["total_ns"]/pair["batch"]["total_ns"]


def pairs(a,base,sources,root,main,data,edit=None):
    results,order = [],[]
    with scratch(root):
        for i in range(a.pairs):
            pair = {}
            for side in SIDES[::(-1 if (i+int(a.reverse))%2 else 1)]:
                # Identical member names and identical main throughout the comparison.
                with TemporaryDirectory(dir=root) as temporary:
                    pair[side] = execute(a,base,sources,side,Path(temporary),main,data,edit)
                    print(i,side,{k:v for k,v in pair[side].items() if k.endswith("_ns")},
                          flush=True)
            order.append(list(pair))
            ratio = validate(pair)
            need(not results or all(results[0]["gcc"][k]==pair["gcc"][k]
                                    for k in ("products","members","archive","app")),
                 "changed output across rounds")
            print("linked speedup",round(ratio,4),flush=True)
            results.append(pair)
    return dict(reverse=a.reverse,order=order,runs=results)


def launch(a):
    raw = read(Path("report.json.gz"))[0]
    data = json.loads(gzip.decompress(raw))
    m.validate_dates(data,a.source)
    base,sources,context = configure(a)
    need(data["context"]==context and context["kind"]=="object" and
         len(sources)==data["summary"]["clean"]==47 and
         set(data["summary"]["changed_products"])==CHANGED and
         digest(read(base.header)[0])==AFTER,"native complete datestring run required")
    previous = Slots(Path("slots")).load()
    validate_parent(data,previous)
    with TemporaryDirectory(dir=a.work) as name:
        root = Path(name)
        main = root/"probe.o"
        src = root/"probe.cpp"
        src.write_bytes(MAIN)
        command(base.tool.env,[base.tool.ref,*base.flags,"-c",src,"-o",main])
        result = pairs(a,base,sources,root,main,data)
        need(digest(read(base.header)[0])==AFTER and read(Path("report.json.gz"))[0]==raw
             and configure(a)[2]==context and Slots(Path("slots")).load()==previous,"context changed during comparison")
        return dict(format=2,parent=digest(raw),scripts=m.scripts(),main=digest(MAIN),
                    measurement=digest(Path(__file__).read_bytes()),**result)


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--mkspec",type=Path)
    cli.add_argument("--autogen",type=Path,required=True)
    cli.add_argument("--out",type=Path,required=True)
    cli.add_argument("--pairs",type=int,choices=(1,2,4),default=2)
    cli.add_argument("--reverse",action="store_true")
    a = native.options(cli)
    os.umask(0o077)
    a.autogen = a.autogen.resolve(strict=True)
    if a.mkspec:
        a.mkspec = a.mkspec.resolve(strict=True)
    need(a.sysroot is None and not a.out.exists() and not a.out.is_symlink()
         and not a.out.resolve().is_relative_to(a.work)
         and not a.out.resolve().is_relative_to(a.source),"use fresh external result")
    with chdir(a.work):
        result = launch(a)
    with a.out.open("xb") as f:
        f.write(canonical(result)+b"\n")
