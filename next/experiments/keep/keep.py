#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Retain one eligible individual C++ parser from the first real compilation.

Run next to the installed lab4 package, without changing any installed files.
"""
from contextlib import contextmanager
from pathlib import Path
from subprocess import SubprocessError,TimeoutExpired
import sys

ROOT=Path("/usr/lib/igcc-lab")


def extension(editor,path):
    class Selected(editor.Lane):
        def compile(self,task,check,editing,event):
            event["kept_file"]=True
            return super().compile(task,check,editing,event)

    class Slots(editor.Slots):
        def __init__(self,root,count,engine,*,overlap=False):
            super().__init__(root,count,engine,overlap=overlap)
            # One additional sleeping parent, with its own scratch files.
            # The build and its pool of launcher handlers still use -jN.
            self.saved=Selected(root,count,engine)

        @contextmanager
        def reserve(self,task):
            if task.mode=="single" and task.path==path:
                with self.lock:
                    lane=None if self.saved.busy else self.saved
                    if lane:
                        lane.busy=True
                        lane.overlap=self.overlap and not any(x.busy for x in self.all)
                try:
                    yield lane
                finally:
                    if lane:
                        with self.lock:
                            lane.busy=False
                return
            with super().reserve(task) as lane:
                # Include the selected file in the idle-slot test of lab4.
                if isinstance(lane,editor.Lane):
                    with self.lock:
                        if self.saved.busy:
                            lane.overlap=False
                yield lane

        def close(self):
            try:
                super().close()
            finally:
                try:
                    self.saved.close()
                except (OSError,ValueError,TimeoutExpired):
                    self.saved.close(force=True)

    class Index(editor.Index):
        def read(self,refresh=False):
            tasks,reused=super().read(refresh)
            if not reused and not any(t.mode=="single" and t.path==path for t in tasks.values()):
                print("igcc-lab: selected input has no individual route, using normal scheduling",
                      file=sys.stderr,flush=True)
            return tasks,reused

    return Slots,Index


def run(engine,argv):
    if len(argv)<2 or argv[0] in ("-h","--help"):
        print("usage: python3 -IB keep.py SOURCE.cpp BUILD_DIR [igcc-lab edit options]\n"
              "Use the individual parser for this file on its first requested compilation.\n"
              "The extra parent stays in memory until a refresh, a refusal or session close.")
        return 0 if argv and argv[0] in ("-h","--help") else 2
    path=Path(argv[0]).resolve(strict=True)
    if not path.is_file() or path.suffix!=".cpp":
        raise ValueError("expected one C++ source")
    engine=engine.resolve(strict=True)
    sys.path.insert(0,str(engine))
    import session
    import editor
    if (session.VERSION!="0.5.1~lab4" or Path(session.__file__).parent!=engine or
            Path(editor.__file__).parent!=engine):
        raise ValueError("requires igcc-lab 0.5.1~lab4")
    original=editor.Slots,editor.Index
    try:
        editor.Slots,editor.Index=extension(editor,path)
        return session.main(argv[1:],engine=engine,edit=True)
    finally:
        editor.Slots,editor.Index=original


if __name__=="__main__":
    try:
        sys.exit(run(ROOT,sys.argv[1:]))
    except (ImportError,OSError,SubprocessError,ValueError) as exc:
        print("igcc-lab:",exc,file=sys.stderr)
        sys.exit(2)
