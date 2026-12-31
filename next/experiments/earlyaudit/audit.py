#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cross-check three independent GCC 16.2 frontends on self-contained sources."""
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from platform import machine, system
import re
import subprocess
from tempfile import TemporaryDirectory

OLD = ("lookup","inherit","overload","parse","template","other","conversion")
NEW = {"diagnostic":20, "warn":20, "cpp26":26, "cpp23":23, "concepts":20, "coroutines":20,
       "DRs":20, "cpp2a":20, "cpp1z":17, "cpp1y":14, "init":20, "ext":20, "cpp0x":11}
MARKER = b"binding-counts "


def require(ok, why):
    if not ok:
        raise ValueError(why)


def eligible(text):
    return (re.search(rb"\b(class|union|struct)\s+\w",text)
            and not re.search(rb"#|dg-(additional-)?options|dg-ice",text))


def select(tree):
    root = tree/"gcc/testsuite/g++.dg"
    seen = set()
    for folder in (*OLD,*NEW):
        cases = sorted((root/folder).glob("*.C"))
        require(cases,"missing test directory "+folder)
        for path in cases:
            text = path.read_bytes()
            key = sha256(text).digest()
            if key in seen or not eligible(text):
                continue
            seen.add(key)
            if folder in NEW and len(text)<9000:
                yield folder+"/"+path.name, text, ("-std=gnu++%d"%NEW[folder],)


def proof(text):
    lines = text.splitlines(keepends=True)
    counters, = [line for line in lines if line.startswith(MARKER)]
    fields = counters[len(MARKER):].split()
    require(len(fields)==15 and all(v.isdigit() for v in fields),"counter format")
    calls,bases,attempts,hits,mismatch,*rest = map(int, fields)
    require(not mismatch and hits<=attempts and attempts+bases<=calls
            and sum(rest[-6:])==hits, "invalid absence prediction")
    return text.replace(counters,b"",1), Counter(calls=calls,bases=bases,attempts=attempts,hits=hits)


def run(images, job, check=None):
    name,text,flags = job
    with TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        (root/"case.cc").write_bytes(text)
        env = dict(PATH="/usr/bin:/bin",LC_ALL="C",SOURCE_DATE_EPOCH="1750000000",TMPDIR=str(root))
        files = (root/"case.s",root/"case.d")
        reference = None
        for i,image in enumerate(images):
            for path in files:
                path.unlink(missing_ok=True)
            opts = ["-quiet","-nostdinc","-O2","-frandom-seed=earlyaudit","-fdiagnostics-color=never",
                    *flags,"-MD","case.d","-MT","case.o","case.cc","-o","case.s"]
            p = subprocess.run([image,*opts], cwd=root, env=env, capture_output=True, timeout=30)
            diagnostic = p.stderr
            if i==2:
                diagnostic, counts = proof(diagnostic)
            require(not p.stdout and p.returncode in (0,1)
                    and b"internal compiler error" not in diagnostic.lower(),name+" compiler failure")
            outputs = tuple(f.read_bytes() if f.is_file() else None for f in files)
            product = (p.returncode,diagnostic,*outputs)
            if reference is None:
                require((p.returncode==0 and all(outputs)) or (p.returncode==1 and
                        (b"error:" in diagnostic or b"sorry, unimplemented:" in diagnostic)),
                        name+" unexpected output")
                reference = product
            else:
                require(product==reference,name+" output mismatch in frontend "+str(i))
    if check is not None:
        check(name, reference, counts)
    label = ("accepted" if not p.returncode else "unsupported"
             if b"sorry, unimplemented:" in diagnostic else "rejected")
    counts[label] += 1
    counts["exercised"] = int(counts["hits"]>0)
    counts["exercised_errors"] = int(counts["hits"]>0 and label=="rejected")
    counts["fallback"] = int(counts["calls"]>counts["hits"])
    counts["fallback_errors"] = int(counts["calls"]>counts["hits"] and label=="rejected")
    return counts


def fingerprint(jobs):
    digest = sha256()
    for name,text,flags in jobs:
        digest.update(json.dumps([name,sha256(text).hexdigest(),flags],separators=(",",":")).encode()+b"\n")
    return digest.hexdigest()


def compare(images, jobs, workers, check=None):
    require(len(set(images))==len(images)==3 and 1<=workers<=4,"expected three frontend images")
    total = Counter()
    results = {}
    def one(job):
        return run(images,job,check)
    with ThreadPoolExecutor(workers) as pool:
        for i,(job,row) in enumerate(zip(jobs,pool.map(one,jobs),strict=True),1):
            total.update(row)
            results.setdefault(job[0].split("/")[0],Counter()).update(row)
            if i%500==0:
                print("matched",i,flush=True)
    return dict(host=[system(),machine()], cases=len(jobs), corpus=fingerprint(jobs),
                counts=total, by_group=results)


def options():
    cli = ArgumentParser(description=__doc__)
    for name in ("base","leaf","witness","output"):
        cli.add_argument(name,type=Path)
    cli.add_argument("--jobs",type=int,default=1,choices=range(1,5))
    return cli


def measure(args, jobs, check=None):
    images = [p.resolve(strict=True) for p in (args.base,args.leaf,args.witness)]
    require(not args.output.exists() and jobs,"need fresh report and nonempty tests")
    pins = [sha256(p.read_bytes()).digest() for p in images]
    require(len(set(pins))==3,"identical compiler image")
    result = compare(images,jobs,args.jobs,check)
    require(pins==[sha256(p.read_bytes()).digest() for p in images],"changed test compiler")
    print(result["cases"],dict(result["counts"]),flush=True)
    with args.output.open("x") as out:
        json.dump(result,out,indent=2)
        out.write("\n")
    return result


if __name__ == "__main__":
    cli = options()
    cli.add_argument("--source",type=Path,required=True)
    args = cli.parse_args()
    measure(args,list(select(args.source)))
