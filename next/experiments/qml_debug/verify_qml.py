#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare QML source files, generated C++ bytes and two independent DWARF selections."""
import json
from probe_qml import HERE, FILES, q, need, digest
from check_trials import read, common, positive, debug, success


def verify():
    doc=read("pilot",HERE/"results")
    engine=json.loads((HERE.parent/"dwarf/results/identity.json").read_bytes())["cc1plus"]
    common(doc,engine)
    need(doc["scripts"]=={k:digest((HERE/k).read_bytes()) for k in FILES},"different probe")
    screen=read("screen",HERE.parent/"qml/results")
    original=screen["inputs"]
    ordered=[r["file"] for r in screen["pairs"][0]["shared"]["rows"]]
    seen=doc["inputs"]
    need(seen["revision"]==q.PIN and all(seen[k]==original[k] for k in ("flags","qt","tool")),
         "different generator, input or base options")
    files=seen["files"]
    need(6==len(files) and files.keys()==original["files"].keys(),"different module")
    for name,item in files.items():
        need(positive(item["ns"]) and all(item[k]==original["files"][name][k]
             for k in ("cpp","cut","source","size")),"different C++")
    need([r["mode"] for r in doc["runs"]]==["normal","v4"],"wrong debug settings")
    for r in doc["runs"]:
        records=r["rows"]
        need([o["file"] for o in records]==ordered and positive(r["setup"]) and
             r["shared"]>=sum(o["ns"] for o in records)+r["setup"] and
             r["fresh"]>=sum(o["reference_ns"] for o in records),"order or timing")
        for o in records:
            success(o["reference"])
            need(positive(o["ns"]) and positive(o["reference_ns"]) and
                 o["reference"]==o["candidate"] and not o["changed"],"output mismatch")
            debug(o["debug"],4 if r["mode"]=="v4" else 5)
        print(r["mode"],len(records),"exact, seconds shared and fresh",
              round(r["shared"]/1e9,4),round(r["fresh"]/1e9,4))


if __name__=="__main__":
    verify()
