#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pin a second GNU input set using paths and source only, before getting compiler results."""
from argparse import ArgumentParser
from collections import Counter,defaultdict
import gzip
from hashlib import file_digest
import json
from pathlib import Path
import re
import sys
import tarfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import gxx_cases as old
from trials import digest,require,save

RESULTS=HERE/"results"
GROUPS={
    "parse":(256,(98,11,17,23)),
    "overload":(128,(98,11,17,20)),
    "lookup":(96,(3,14,20)),
    "init":(96,(3,11,17,23)),
    "expr":(96,(98,14,20)),
    "template":(96,(3,11,17,23)),
    "cpp0x":(96,(11,)), "cpp1y":(72,(14,)), "cpp1z":(72,(17,)),
    "cpp2a":(96,(20,)), "cpp23":(96,(23,)), "cpp26":(96,(26,)),
    "concepts":(96,(20,)), "reflect":(64,(26,)),
}
# Do not turn DejaGnu annotations into shell arguments. Skip cases that
# need external files, source partitions or direct assembler inclusion.
EXTERNAL=re.compile(rb"(?mi)^\s*(?:#|%:)\s*(?:include|embed|import|line)|\b(?:import|module)\s|\.incbin")
LIMIT=24*1024


def allowed(key):
    if not re.fullmatch(r"[a-z0-9]+/[A-Za-z0-9_+.-]+\.C",key) or ".." in key:
        return False
    return key.split("/")[0] in GROUPS and not any(re.fullmatch(p,key[:-2]) for p,_,_ in old.GROUPS)


def order(key):
    return digest(("igcc-16.2-holdout/"+key).encode())


def flags(key):
    family=key.split("/")[0]
    choices=GROUPS[family][1]
    n=int(order(key)[:8],16)
    mode=choices[(n>>1)%len(choices)]
    dialect="c++" if n&1 else "gnu++"
    args=[f"-std={dialect}{mode:02d}","-O0","-g" if n&32 else "-g0",
          "-fdiagnostics-color=never","-fmax-errors=8","-fchecking=1"]
    if family=="reflect":
        args.append("-freflection")
    return args


def select(archive):
    with archive.open("rb") as f:
        require(file_digest(f,"sha256").hexdigest()==old.GNU,"wrong GNU version")
    groups=defaultdict(dict)
    with tarfile.open(archive,"r|xz") as tf:
        for m in tf:
            if not m.isfile() or not m.name.startswith(old.PREFIX) or not 0<m.size<=LIMIT:
                continue
            k=m.name[len(old.PREFIX):]
            if not allowed(k):
                continue
            x=tf.extractfile(m).read()
            if EXTERNAL.search(x) or b"\0" in x or b"\\\n#" in x:
                continue
            group=groups[k.split("/")[0]]
            require(k not in group and len(x)==m.size,"duplicate source")
            group[k]=x
    batch={}
    sizes={}
    for key,(maximum,_) in GROUPS.items():
        g=groups[key]
        sizes[key]=len(g)
        for k in sorted(g,key=order)[:maximum]:
            batch[k]=g[k]
    data=dict(format=1,archive=old.GNU,script=digest(Path(__file__).read_bytes()),available=sizes,
              previous=digest(Path(old.__file__).read_bytes()),
              cases={k:dict(source=digest(v),flags=flags(k)) for k,v in batch.items()})
    verify(data)
    return data,batch


def verify(data):
    require(data["format"]==1 and data["archive"]==old.GNU
            and data["script"]==digest(Path(__file__).read_bytes())
            and data["previous"]==digest(Path(old.__file__).read_bytes()),"selection recipe")
    groups=Counter()
    modes=set()
    for k,v in data["cases"].items():
        require(allowed(k) and re.fullmatch("[0-9a-f]{64}",v["source"]) and v["flags"]==flags(k),"input")
        groups[k.split("/")[0]]+=1
        modes.add(v["flags"][0])
    require(set(data["available"])==set(GROUPS) and len(modes)==16 and
            groups=={k:min(n,data["available"][k]) for k,(n,_) in GROUPS.items()}
            and min(groups.values())>=50,"missing category or dialect")
    return groups


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("--new",action="store_true")
    opts=cli.parse_args()
    path=RESULTS/"selection.json.gz"
    d,inputs=select(opts.archive)
    print(len(inputs),dict(verify(d)))
    if opts.new:
        require(not path.exists(),"existing manifest")
        save(path,d)
    else:
        require(d==json.loads(gzip.decompress(path.read_bytes())),"source list differs")
