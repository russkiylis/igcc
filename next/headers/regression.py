#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the released lab4 regressions against an installed lab5 candidate.

Only the three version assertions in the test sources change. The installed
program, test inputs, output comparisons and recorded reports are untouched.
"""
from argparse import ArgumentParser
from contextlib import contextmanager
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
NEXT=HERE.parent
OLD=NEXT/"debug"
MODES=("smoke","switches","faults","fallbacks","dialects","tasks")
FILES=("stage","smoke","switches","faults","fallbacks","debug_cases","state_checks")
ALIASES=("editor","launch","experiments","lab","tools")
VERSION="0.5.1~lab5"
ORIGINAL="0.5.1~lab4"


def require(ok,why):
    if not ok:
        raise ValueError(why)


def digest(binary):
    return sha256(binary).hexdigest()


def copy_text(name):
    text=(OLD/(name+".py")).read_text()
    count=1 if name in ("stage","smoke","switches") else 0
    require(text.count(ORIGINAL)==count,"review new version assertions")
    return text.replace(ORIGINAL,VERSION)


@contextmanager
def suite():
    with TemporaryDirectory() as tmp:
        parent=Path(tmp).resolve()
        for name in ALIASES:
            (parent/name).symlink_to(NEXT/name,target_is_directory=True)
        folder=parent/"debug"
        folder.mkdir()
        for name in FILES:
            (folder/(name+".py")).write_text(copy_text(name))
        yield folder


def validate(folder,mode,data,engine,client):
    # Run in a fresh interpreter to keep imports of the two pinned versions separate.
    sys.path.insert(0,str(folder))
    import stage
    require(stage.VERSION==VERSION and Path(stage.__file__).parent==folder,"wrong fixture version")
    if mode in ("smoke","switches"):
        import state_checks
        fn=state_checks.basic if mode=="smoke" else state_checks.nested
        fn(data,engine,client)
    elif mode=="faults":
        import faults
        faults.validate(data,engine,client)
    elif mode=="fallbacks":
        import fallbacks
        require(data["client"]==client and
                data["script"]==digest(copy_text(mode).encode()),"fallback script or launcher")
        fallbacks.check(data)
    else:
        import debug_cases
        target="dialects" if mode=="dialects" else "checked"
        require(data["test"]==target and data["runner"]==digest(copy_text("debug_cases").encode()),
                "wrong language fixture")
        debug_cases.validate(data,target)


def run(folder,o):
    target=o.mode
    args=[o.report]
    if o.mode in ("smoke","switches"):
        args=["--out",o.report]
    elif o.mode in ("dialects","tasks"):
        target="debug_cases"
        args=["dialects" if o.mode=="dialects" else "checked",o.report]
        if o.mode=="tasks":
            require(o.source and o.source.is_file(),"QtConcurrent source required")
            args+=["--source",o.source.resolve()]
    require(not o.report.exists(),"new report required")
    version=subprocess.check_output(["igcc-lab","--version"],text=True).strip()
    require(version=="igcc-lab "+VERSION,"expected lab5 on the isolated test host")
    subprocess.run([sys.executable,"-B",folder/(target+".py"),*args],check=True)
    return (digest(Path("/usr/lib/igcc-lab/cc1plus").read_bytes()),
            digest(Path("/usr/bin/igcc-lab-launch").read_bytes()))


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("mode",choices=MODES)
    cli.add_argument("report",type=Path)
    cli.add_argument("--source",type=Path)
    cli.add_argument("--verify",nargs=2,metavar=("CC1PLUS_SHA256","CLIENT_SHA256"))
    opts=cli.parse_args()
    with suite() as folder:
        binary,client=opts.verify or run(folder,opts)
        require(all(re.fullmatch("[0-9a-f]{64}",s) for s in (binary,client)),"hashes")
        raw=gzip.decompress(opts.report.read_bytes())
        require(not re.search(rb"/(work|Users|tmp|home)/|192\.168\.|ssh-ed25519",raw),"private path")
        validate(folder,opts.mode,json.loads(raw),binary,client)
        print(opts.mode,digest(raw))
