#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recheck the exact short-name experiment independently of the two table cases."""
from argparse import ArgumentParser
import json
from pathlib import Path
from replace import HERE,PIN,generate
from time_ids import BASIC,SPEC
from trials import digest,require
from verify_trials import TRACK,evidence,trial

RESULTS=HERE/"results"
TOOLS=("build","ids.mk","replace.py","recent.inc","time_ids.py","exercise.cc","table_cases.py",
       "../verify_trials.py")


def counts(c):
    require(set(c)==set(SPEC.names) and all(type(v) is int and v>=0 for v in c.values()),"counts")
    require(c["eligible"]==c["found"]+c["absent"] and
            c["eligible"]>=c["occupied"]>=c["equal_tag"]>=c["hits"]>0
            and c["found"]>=c["hits"] and c["hops"]>=c["avoided_hops"]
            and c["equal_tag"]<=c["compares"]<=12*c["equal_tag"],"inconsistent lookup counts")


def summary(k,c):
    print(k,"verified hits",c["hits"],"of",c["eligible"],"saved probes",c["avoided_hops"],
          "of",c["hops"],"resets",c["expansions"],c["retired"])


def verify(source=None):
    unit=generate((source/"libcpp/symtab.cc").read_bytes()) if source else None
    meta,d=evidence(RESULTS,TOOLS,PIN,unit,("basic",))
    trial(d["basic"],meta,SPEC,BASIC,counts,summary)
    if source:
        import table_cases
        table_cases.exercise(source)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--source",type=Path)
    verify(cli.parse_args().source)
