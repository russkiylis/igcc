#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check GNU/LLVM/native writers, object names, archive bytes and relinked programs."""
import gzip
import json
from pathlib import Path

import index_trial as b
import verify_angle as v
from index_trial import need, digest, sha
from verify_angle import audit

RESULTS=b.HERE/"results"
BIN="0d4db87bde7a7f9acf80ee40382d41137563e49f5151a1ff703f92ff42f009ce"


def reference():
    ref=json.load(gzip.open(v.RESULTS/"first.json.gz"))
    v.validate(ref,"first")
    return ref


def toolset(meta,binary,ref):
    need(binary==BIN and meta==dict(source=sha(b.CODE),runner=sha(Path(b.__file__)),flags=list(b.FLAGS),
         compiler=ref["compiler"]["exp2"],gnu="GNU ar (GNU Binutils for Debian) 2.44",
         llvm="Debian LLVM version 19.1.7"),"archiver toolchain")


def check(d,mode,ref):
    expected=b.ORDERS if mode=="full" else (b.MODES,)
    need(d["format"]==1 and d["mode"]==mode and d["jobs"]==2 and d["inputs"]==ref["scripts"]
         and d["options"]==ref["options"] and d["sources"]==ref["sources"],"original data")
    toolset(d["meta"],d["binary"],ref)
    e=ref["products"][0]
    p=d["product"]
    need(v.sha(p["lib"]) and v.sha(p["app"]) and p["result"]==e["result"] and
         p["objects"].keys()==e["objects"].keys() and
         all(v.sha(x["obj"]) and v.sha(x["deps"]) and v.pos(x["count"]) for x in p["objects"].values()),
         "control products")
    need(len(d["names"])==47 and set(d["names"])=={n+".o" for n in set(p["objects"])-{"probe.cpp"}},
         "member list")
    need([r["side"] for r in d["runs"]]==[key for order in expected for key in order],"writer order")
    need(all(v.pos(r["ns"]) and r["size"]==d["size"]==44053290 and r["sha"]==p["lib"]
             for r in d["runs"]),"different library")
    need(d["outputs"]=={k:dict(app=p["app"],members=d["names"]) for k in b.MODES},"linked outputs")


def verify():
    ref=reference()
    index=json.loads((RESULTS/"identity.json").read_bytes())
    need(set(index)=={"screen","full"}=={p.name[:-8] for p in RESULTS.glob("*.json.gz")},"studies")
    for mode,h in index.items():
        raw=gzip.decompress((RESULTS/(mode+".json.gz")).read_bytes())
        need(digest(raw)==h and not audit.PRIVATE.search(raw),"report identity")
        d=json.loads(raw)
        check(d,mode,ref)
        print(mode,b.summary(d))
    intel = b.HERE / "intel" / "results"
    manifest = json.loads((intel / "identity.json").read_bytes())
    need({"index-full","pilot"} <= set(manifest), "missing Intel controls")
    raw = gzip.decompress((intel / "index-full.json.gz").read_bytes())
    need(digest(raw)==manifest["index-full"] and not audit.PRIVATE.search(raw),"Intel identity")
    data = json.loads(raw)
    check(data,"full",ref)
    print("intel full",b.summary(data))


if __name__=="__main__":
    verify()
