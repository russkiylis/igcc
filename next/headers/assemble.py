#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage a private prototype from the published runtime plus three independent trials."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from stat import S_IXUSR
import sys

HERE=Path(__file__).resolve().parent
NEXT=HERE.parent
EXP=NEXT/"experiments"
sys.path.insert(0,str(NEXT/"debug"))
import stage
from stage import need

VERSION="0.5.1~lab5"
DRIVERS=("cxx","nested","guarded")
EXTRA={
    "gate.py":EXP/"qtguards/route.py",
    "notices.py":HERE/"filter.py",
    "retained.py":EXP/"keep/keep.py",
    "subdirs.py":EXP/"qmlpaths/edit_subfolders.py",
    "guarded":HERE/"guarded",
    "nested":NEXT/"lab/nested",
    "cxx":NEXT/"lab/cxx",
}


def change(text,old,new):
    need(text.count(old)==1,"expected a reviewed runtime context")
    return text.replace(old,new)


def editor(text):
    text=change(text,"from planner import select","from planner import select\nfrom gate import Guarded")
    text=change(text,"tasks = select(rows, self.folder, self.env, self.minimum)",
                "tasks = select(rows, self.folder, self.env, self.minimum, guards=self.slots.guards)")
    # The nested branch can only stop *after* the first include. If there
    # are no more complete include lines, compile from the original prefix,
    # exactly as for the first build. A real refusal still falls back.
    text=change(text,'''        if editing and task.mode == "nested" and not p.active:
            promotion = p.promote(source, second_cut(data, cut))''',
                '''        if (editing and task.mode == "nested" and not p.active
                and (deeper := second_cut(data, cut)) > cut):
            promotion = p.promote(source, deeper)''')
    text=change(text,"class Slots(Pool):","class Slots(Pool):\n    guards = False\n")
    text=change(text,'            engine = self.engine/("nested" if task.mode == "nested" else "cxx")',
                  '''            if isinstance(task, Guarded):
                engine = self.engine/"guarded"
            else:
                engine = self.engine/("nested" if task.mode == "nested" else "cxx")''')
    return change(text,"        source = task.path\n",
                    '        if isinstance(task, Guarded):\n            event["guarded"] = True\n'
                    '        source = task.path\n')


def planner(text):
    text=change(text,"import routes\n","import routes\nfrom gate import choices\nfrom subdirs import eligible\n")
    text=change(text,'    if inside and src.parent.name=="qmlcache" and src.name.endswith("_qml.cpp"):',
                '''    if (inside and src.parent.name=="qmlcache" and src.name.endswith("_qml.cpp")
            or eligible(src,folder,flags)):''')
    text=change(text,"def select(rows, folder, env, minimum):","def select(rows, folder, env, minimum, *, guards=False):")
    return change(text,"            task,pair = routes_for(*decode(row,folder,check))",
                  """            common,debug = decode(row,folder,check)
            if guards:
                task,pair = choices(common,debug,routes_for)
            else:
                task,pair = routes_for(common,debug)""")


def gate(text):
    text=change(text,"from routes import Task,need,plan",
                "from routes import Task,need,plan\nfrom notices import normalized")
    return change(text,"shared=(tail,outer[1],head[1],head[3],head[4])",
                  "shared=(tail,normalized(outer[1]),normalized(head[1]),head[3],head[4])")


def session(text):
    text=change(text,'VERSION = "'+stage.VERSION+'"','VERSION = "'+VERSION+'"')
    text=change(text,'        cli.add_argument("--overlap",',
                '''        cli.add_argument("--guards", action="store_true",
                         help="try shared parsing through simple #ifndef guards (experimental)")
        cli.add_argument("--keep", type=Path, metavar="FILE.cpp",
                         help="retain one eligible individual parser from its first compilation")
        cli.add_argument("--overlap",''')
    return change(text,
                  '''            slots = editor.Slots(root, opts.jobs, engine, overlap=report["overlap"])
            index = editor.Index(folder, ENV, opts.minimum, slots)''',
                  '''            report["guards"] = opts.guards
            report["keep"] = opts.keep is not None
            workers, database = editor.Slots, editor.Index
            if opts.keep is not None:
                import retained
                selected = opts.keep.resolve(strict=True)
                need(selected.is_file() and selected.suffix == ".cpp", "expected one C++ source")
                workers, database = retained.extension(editor, selected)
            slots = workers(root, opts.jobs, engine, overlap=report["overlap"])
            slots.guards = opts.guards
            index = database(folder, ENV, opts.minimum, slots)''')


def extract(text,marker):
    need(text.count(marker)==1,"unexpected entry point")
    return text[:text.index(marker)].rstrip()+"\n"


def contents():
    # Only ship the predicates and classes used at runtime. No benchmark
    # entry points or command-line patching of the previous installation.
    data={k:f.read_bytes() for k,f in {**stage.RUNTIME_FILES,**EXTRA}.items()}
    converters={
        "editor.py":editor,"session.py":session,"planner.py":planner,"gate.py":gate,
        "retained.py":lambda t:extract(t,"def run(engine,argv):"),
        "subdirs.py":lambda t:extract(t,"def wrap(routes_for,Task):"),
    }
    for k,fn in converters.items():
        data[k]=fn(data[k].decode()).encode()
    for k,v in data.items():
        if k.endswith(".py"):
            compile(v,k,"exec")
    return data


def hashes():
    return {k:sha256(raw).hexdigest() for k,raw in contents().items()}


def render(out):
    data=contents()
    need(not out.exists() and not out.is_symlink(),"expected new runtime directory")
    out.mkdir(mode=0o700)
    for k,v in data.items():
        with (out/k).open("xb") as f:
            f.write(v)
        (out/k).chmod(0o755 if k in DRIVERS else 0o644)
        need(bool((out/k).stat().st_mode&S_IXUSR)==(k in DRIVERS),"script mode")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    render(p.parse_args().out)
