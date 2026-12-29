#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Regression for a first include immediately followed by a function body."""
from collections import Counter
from hashlib import sha256
import gzip
import json

from verify_mixed import HERE,assemble,need,validate

PRIOR="e018f41554df09de8d4722bfd69c5a6a4acb8fa05af3de6dc18787e71823a6fa"
OLD="""        if editing and task.mode == "nested" and not p.active:
            promotion = p.promote(source, second_cut(data, cut))"""
NEW="""        if (editing and task.mode == "nested" and not p.active
                and (deeper := second_cut(data, cut)) > cut):
            promotion = p.promote(source, deeper)"""


def check():
    raw=gzip.decompress((HERE/"before/mixed-full.json.gz").read_bytes())
    need(sha256(raw).hexdigest()==PRIOR,"previous run")
    old=json.loads(raw)
    new=json.load(gzip.open(HERE/"results/mixed-full.json.gz"))
    validate(new,new,True)
    content=assemble.contents()["editor.py"].decode()
    prior=sha256(assemble.change(content,NEW,OLD).encode()).hexdigest()
    need(old["runtime"]==dict(new["runtime"],**{"editor.py":prior}),"different runtime")
    need([k for k in sorted(old) if new[k]!=old[k]]==["cases","runtime"],"different inputs")
    counts=Counter()
    for before,after in zip(old["cases"],new["cases"],strict=True):
        flags=after["flags"]
        need(before["flags"]==flags,"dialect")
        if "-g0" in flags:
            # Other configurations embed their distinct temporary paths.
            need(before["products"]==after["products"],"non-debug products")
        for a,b in zip(before["runs"],after["runs"],strict=True):
            mode=b["side"]
            need(a["side"]==mode and a["values"]==b["values"],"observable result")
            if mode=="default":
                continue
            for i,(step,now) in enumerate(zip(a["report"]["steps"],b["report"]["steps"],strict=True)):
                need(not step["status"] and step["launched"]==now["launched"],"failed step")
                if not i:
                    need(step["results"]==now["results"],"first build")
                    continue
                refused="-g3" not in flags and (i in (7,8) or (mode!="ordinary" and 2<=i<=5))
                want="promotion refused" if refused else "shared"
                need(step["results"]=={want:1} and step["direct"]==int(refused) and
                     now["results"]=={"shared":1} and now["direct"]==0,"wrong edit decision")
                if refused:
                    x,=step["events"]
                    y,=now["events"]
                    need(x["mode"]==y["mode"]=="nested" and x["promotion_ns"]>0 and
                         "promotion_ns" not in y and y["body"] is False,"reused the wrong boundary")
                    counts[mode]+=1
    need(counts=={"ordinary":14,"trial":42,"checked":42},"missed nested edit")
    print("Unnecessary ordinary compilations avoided",dict(counts))


if __name__=="__main__":
    check()
