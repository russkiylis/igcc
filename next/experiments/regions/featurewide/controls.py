#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Always rebuild. Check actual effects of alternate switches independently of the cache."""
from argparse import ArgumentParser
from contextlib import chdir
import json
from pathlib import Path
import re
from wide import (HEADERS, Test, compile_one, collect, definitions, digest, inventory,
                  need, options, prepare, stream)
from labels import compare

CASES = {"changestatecommand.cpp": ("version_tagging", "datestring"),
         "inputeventcommand.cpp": ("version_tagging", "datestring", "wheelevent", "library", "xcb")}


def pair(test, src):
    test.clear()
    base = collect(test,compile_one(test,src,False))
    test.clear()
    extra = collect(test,compile_one(test,src,True))
    need(base == extra, "control mismatch")
    return base,stream()


def run(a):
    prepare(a)
    files = {x.name:x for x in inventory(a.source)}
    with chdir(a.work):
        test = Test(a)
        qt = Path.cwd()/"qt6"
        flags, inputs = definitions(qt)
        report = {}
        for filename, keys in CASES.items():
            src = files[filename]
            before, observed = pair(test,src)
            need(before[:2]==(0,b""),"baseline")
            edits = report[filename] = {}
            for feature in keys:
                name, sign = flags[feature]
                path = qt/next(n for n in HEADERS if Path(n).name==name)
                need(sign==1 and path.resolve()==path and path.stat().st_nlink==1,"copy only")
                data = path.read_bytes()
                pattern = rb"(?m)^(#define QT_FEATURE_"+feature.encode()+rb" )1$"
                changed, count = re.subn(pattern,rb"\g<1>-1",data)
                need(count==1,"one sign")
                path.write_bytes(changed)
                after, _ = pair(test,src)
                path.write_bytes(data)
                row = dict(events=observed.get(feature,""), status=after[0],diagnostics=bool(after[1]),
                           equal_product=before[2]==after[2],equal_deps=before[3]==after[3])
                if test.tool.cross and after[2] and not row["equal_product"]:
                    row.update(compare(before[2],after[2]))
                edits[feature]=row
                print(filename,feature,row,flush=True)
        with Path("controls.json").open("x") as f:
            json.dump(dict(format=1,kind=test.manifest["kind"],images=test.tool.identities,
                           headers=inputs,edits=report,script=digest(Path(__file__).read_bytes())),
                      f,indent=2,sort_keys=True)
            f.write("\n")


if __name__=="__main__":
    run(options(ArgumentParser(description=__doc__)))
