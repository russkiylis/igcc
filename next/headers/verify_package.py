#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay package evidence without running or installing any downloaded binaries."""
import gzip
import json
import subprocess
import sys

import plan_tool
from package_files import HERE, NEXT, PUBLIC, RESULTS, digest, file_sha, metadata, need, source_names
import record_package as repeat
import regression as suite

COMPAT=HERE/"compat/results"
CHECKS=("regression.py","package_files.py","verify_package.py")


def check_build(info,image):
    build=json.loads((RESULTS/"rebuild.json").read_bytes())
    old=json.loads((NEXT/"experiments/reproduce/results/comparison.json").read_bytes())["results"]["release"]
    fresh=build["repeat"]
    stages=old["stages"]
    expected={k:stages[k] for k in ("native","watch","edit","debug")}
    expected.update(guards=image["native"],layout=image["compiler"])
    need(build["format"]==1 and build["original"]==fresh and fresh["compiler"]==expected
         and fresh["options"]==old["options"] and fresh["count"]==old["objects"]==798
         and len(fresh["objects"])==64 and int(fresh["objects"],16)>0,"compiler or object differences")
    need(build["scripts"]=={k:repeat.sha(HERE/k) for k in repeat.SCRIPTS},"reproduction scripts")
    need(build["archive"]==info["assets"][PUBLIC+"_source.tar.xz"] and
         fresh["package"]==info["assets"][PUBLIC+".deb"] and build["source_files"]==len(source_names(info)),
         "release consistency")
    print(fresh["count"],"objects, 6 compilers and the Debian package matched")


def check():
    pins=json.loads((COMPAT/"identity.json").read_bytes())
    need(pins["checks"]=={k:file_sha(HERE/k) for k in CHECKS} and pins["format"]==1
         and pins["package"]==file_sha(RESULTS/"package.json")
         and pins["rebuild"]==file_sha(RESULTS/"rebuild.json"),"package checks")
    info=metadata()
    image=json.loads((RESULTS/"identity.json").read_bytes())["image"]
    check_build(info,image)
    need({*suite.MODES,"example"}==set(pins["reports"])=={p.name[:-8] for p in COMPAT.glob("*.json.gz")},
         "regression test set")
    import example
    raw=gzip.decompress((COMPAT/"example.json.gz").read_bytes())
    observed=json.loads(raw)
    need(pins["reports"]["example"]==digest(raw) and
         observed["files"]=={"igcc-lab-plan":digest(plan_tool.source()),
                             "igcc-lab-report":file_sha(NEXT/"tools/session_report.py"),
                             "example.py":file_sha(HERE/"example.py")},"installed tutorial tools")
    example.validate(observed)
    for mode in suite.MODES:
        path=COMPAT/(mode+".json.gz")
        need(pins["reports"][mode]==digest(gzip.decompress(path.read_bytes())),"different report")
        subprocess.run([sys.executable,"-B",HERE/"regression.py",mode,path,
                        "--verify",info["cc1plus"],info["client"]],check=True)


if __name__=="__main__":
    check()
