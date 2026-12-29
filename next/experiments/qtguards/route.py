# SPDX-License-Identifier: GPL-3.0-or-later
"""Add guarded pairs to a private copy of lab4's planner. No project commands run here."""
from dataclasses import dataclass
from pathlib import Path
import re

from routes import Task,need,plan

NAME=rb"([A-Z][A-Z0-9_]{0,60}_H)"
PATH=rb"[A-Za-z0-9_][A-Za-z0-9_.+/-]*"
INCLUDE=rb'(<'+PATH+rb'>|"'+PATH+rb'")'
FIRST=re.compile(rb"("+plan.BANNER+rb")#ifndef "+NAME+rb"\n#define \2\n("+plan.BANNER+rb")#include "+INCLUDE+rb"\n")


def inspect(src):
    data=plan.regular(src,plan.MAX_SOURCE,8193)
    outer=plan.OUTER.match(data)
    need(outer and outer.end()<min(len(data),8192),"unsupported guarded source")
    for tail in (".h","_p.h"):
        h=src.with_name(src.stem+tail)
        if outer[2]!=h.name.encode():
            continue
        need(h.resolve(strict=True)==h,"indirect guarded header")
        body=plan.regular(h,plan.MAX_SOURCE,8193)
        head=FIRST.match(body)
        need(head and head.end()<min(len(body),8192),"unsupported header layout")
        need(b"//" not in head[4] and b".." not in head[4],"ambiguous path")
        # The virtual grouping key never replaces the two real byte strings.
        # Only the nested compiler can authorize a change of macro or source.
        shared=(tail,outer[1],head[1],head[3],head[4])
        return outer[0],head[0],shared,data
    raise ValueError("not a sibling header")


@dataclass(frozen=True)
class Guarded(Task):
    shared: tuple

    @property
    def group(self):
        return (self.folder,self.compiler,self.flags,self.path.parent,Path(self.output).parent,
                "guarded",self.shared)

    def read(self):
        first,inner,shared,data=inspect(self.path)
        need((first,inner,shared)==(self.first,self.inner,self.shared),"guard or prefix changed")
        return len(first),data


def choices(common,debug,ordinary):
    single,pair=ordinary(common,debug)
    if not single or "-g3" in single.flags:
        return single,pair
    try:
        first,inner,shared,_=inspect(single.path)
    except (ValueError,OSError):
        return single,pair
    guarded=Guarded(*common,"nested",first,inner,shared)
    return single,(*pair,guarded)
