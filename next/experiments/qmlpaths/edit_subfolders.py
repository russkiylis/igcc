#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Try QML groups in subdirectories without replacing the installed lab4 package."""
from pathlib import Path
import sys


def eligible(src,folder,flags):
    if "-g3" in flags or not src.name.endswith("_qml.cpp") or not src.is_relative_to(folder):
        return False
    parents=src.parent.relative_to(folder).parts
    return any(parents[i:i+2]==(".rcc","qmlcache") for i in range(len(parents)-2))


def wrap(routes_for,Task):
    def extended(common,debug):
        # Decode has already accepted the command and checked the exact flags.
        # The source may only appear later, when Ninja runs qmlcachegen.
        folder,src,out,driver,flags=common
        if eligible(src,folder,flags):
            return None,(Task(*common,"qml",b"",None),)
        return routes_for(common,debug)
    return extended


def run(engine,args):
    engine=engine.resolve(strict=True)
    sys.path.insert(0,str(engine))
    import session
    import planner
    import editor
    if session.VERSION!="0.5.1~lab4" or editor.select is not planner.select:
        raise ValueError("this experiment requires igcc-lab 0.5.1~lab4")
    original=planner.routes_for
    try:
        planner.routes_for=wrap(original,planner.Task)
        return session.main(args,engine=engine,edit=True)
    finally:
        planner.routes_for=original


if __name__=="__main__":
    try:
        sys.exit(run(Path("/usr/lib/igcc-lab"),sys.argv[1:]))
    except (ImportError,OSError,ValueError) as e:
        print("igcc-lab QML:",e,file=sys.stderr)
        sys.exit(2)
