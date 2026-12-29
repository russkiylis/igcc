#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the three-way object and package comparison against the release evidence."""
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re

from compare import HERE, SCRIPTS, STAGES, sha

RESULTS=HERE/"results"
DEBUG=HERE.parents[1]/"debug"/"results"
ARCHIVE="igcc-lab_0.5.1.lab4_amd64_source.tar.xz"
DEB="igcc-lab_0.5.1.lab4_amd64.deb"


def require(ok,what):
    if not ok:
        raise ValueError(what)


def pin(s):
    return isinstance(s,str) and bool(re.fullmatch("[a-f0-9]{64}",s))


def check(d):
    identity=json.loads((DEBUG/"identity.json").read_text())
    raw=gzip.decompress((DEBUG/"rebuild.json.gz").read_bytes())
    require(sha256(raw).hexdigest()==identity["reports"]["rebuild"],"prior rebuild digest")
    first=json.loads(raw)
    require(first["source"]==identity["assets"][ARCHIVE] and
            first["source"] in (HERE/"lab4").read_text() and
            first["original"]["deb"]==identity["assets"][DEB] and
            identity["cc1plus"]==first["original"]["cc1plus"],"published assets")
    require(d["format"]==1 and set(d)=={"format","scripts","results"} and
            d["scripts"]=={k:sha(HERE/k) for k in SCRIPTS},"build recipes")
    runs=d["results"]
    require(set(runs)=={"release","ordinary","fixed"},"expected three trees")
    for rec in runs.values():
        s=rec["stages"]
        require(set(s)==set(STAGES) and all(map(pin,s.values())) and
                rec["objects"]==rec["shared"]==798 and
                all(pin(rec[k]) for k in ("normalized","options","checksum_source")),"build inputs")
    a,b,c=(runs[k] for k in ("release","ordinary","fixed"))
    require(a["changed"]==[] and b["changed"]==["cc1-checksum.o","cc1plus-checksum.o"]
            and a["normalized"]==b["normalized"]!=b["options"] and
            a["options"]!=b["options"] and a["checksum_source"]!=b["checksum_source"],
            "path-sensitive object comparison")
    for rec,old,before in ((a,"original",identity["before_bolt"]),(b,"rebuilt",first["before_bolt"])):
        require(rec["stages"]["debug"]==before and rec["stages"]["layout"]==first[old]["cc1plus"]
                and rec["stages"]["package"]==first[old]["deb"],"rebuild comparison")
    require(b["stages"]["native"]==first["before_hooks"] and
            all(a["stages"][k]!=b["stages"][k] for k in STAGES),"relocated build")
    require(a==c,"fixed paths must reproduce each stage")
    print("relocated: 796/798 GCC objects identical, two generated checksums differ")
    print("fixed: 798/798 GCC objects and all six stage digests agree")
    print(DEB,c["stages"]["package"])


if __name__=="__main__":
    raw=(RESULTS/"comparison.json").read_bytes()
    require(sha256(raw).hexdigest()==(RESULTS/"comparison.sha256").read_text().strip(),"comparison digest")
    check(json.loads(raw))
