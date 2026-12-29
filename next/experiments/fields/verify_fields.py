#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the bounded field lookup trials against pinned sources and compiler outputs."""
from argparse import ArgumentParser
import json
from pathlib import Path

from fields import HERE, PIN, generate
from gxx_fields import TYPES, INVALID
from time_fields import SPEC, BASIC
from trials import digest,require
from verify_trials import TRACK,MORE,corpus,evidence,trial

RESULTS=HERE/"results"
TOOLS=("build","fields.mk","fields.py","index.inc","time_fields.py","exercise.cc",
       "gxx_fields.py","../gxx_cases.py","../seen/gxx_seen.py","../verify_trials.py")


def counts(c,require_hits=True):
    require(set(c)==set(SPEC.names) and all(type(v) is int and v>=0 for v in c.values()),"counts")
    require(c["requests"]>=c["eligible"]==c["admitted"]+c["unproven"]+c["hits"]
            and c["negative"]==c["admitted"]+c["hits"] and (not require_hits or c["hits"]>0) and c["hits"]<=c["avoided"]<=c["visits"]
            and c["visits"]>=c["fields"]>=c["saved_fields"] and c["avoided"]>=c["saved_fields"]
            and c["conflict"]<=c["eligible"]-c["hits"] and c["max_length"]<=c["visits"] and bool(c["max_length"])==bool(c["visits"]),
            "field visit counts")


def summary(k,c):
    print(k,"hits",c["hits"],"of",c["requests"],"visits saved",c["avoided"],"of",c["visits"])


def verify(source=None):
    unit=generate((source/"gcc/tree.cc").read_bytes()) if source else None
    meta,d=evidence(RESULTS,TOOLS,PIN,unit,("basic","more","gnu"))
    trial(d["basic"],meta,SPEC,BASIC,counts,summary)
    trial(d["more"],meta,SPEC,MORE,counts,summary)
    corpus(d["gnu"],meta,SPEC,TYPES,INVALID,counts,"hits")


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--source",type=Path)
    verify(cli.parse_args().source)
