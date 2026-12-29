#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the template type substitution trials against pinned sources and compiler outputs."""
from argparse import ArgumentParser
import json
from pathlib import Path

from replace import HERE, PIN, generate
from gxx_substitute import TYPES, INVALID
from time_subst import SPEC, BASIC
from trials import digest,require
from verify_trials import TRACK,MORE,corpus,evidence,trial

RESULTS=HERE/"results"
TOOLS=("build","../specializations/trial.mk","replace.py","parameter.inc","time_subst.py","exercise.cc",
       "gxx_substitute.py","../gxx_cases.py","../seen/gxx_seen.py","../verify_trials.py")


def counts(c,require_hits=True):
    require(set(c)==set(SPEC.names) and all(type(v) is int and v>=0 for v in c.values()),"counts")
    require(c["calls"]>=c["parameters"]>=c["substituted"]==c["plain"]+c["qualified"]
            and c["flat"]+c["nested"]==c["matched"]<=c["plain"]<=c["unchanged"]<=c["substituted"]
            and (not require_hits or c["matched"]>0),"inconsistent substitution counts")


def summary(k,c):
    print(k,"plain",c["plain"],"of",c["substituted"],"direct",c["flat"],
          "nested",c["nested"],"of",c["calls"],"calls")


def verify(source=None):
    unit=generate((source/"gcc/cp/pt.cc").read_bytes()) if source else None
    meta,d=evidence(RESULTS,TOOLS,PIN,unit,("basic","more","gnu"))
    trial(d["basic"],meta,SPEC,BASIC,counts,summary)
    trial(d["more"],meta,SPEC,MORE,counts,summary)
    corpus(d["gnu"],meta,SPEC,TYPES,INVALID,counts,"matched")


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--source",type=Path)
    verify(cli.parse_args().source)
