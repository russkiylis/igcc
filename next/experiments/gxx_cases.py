#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Differential compile-only probes from a pinned GNU archive, independent of DejaGnu."""
from collections import Counter
from hashlib import file_digest
from pathlib import Path
import re
import tarfile
from tempfile import TemporaryDirectory

from trials import Job, TOOL, compiler, digest, invoke, require, save

GNU = "e6738e29597f733270731aa90600f37ffdc045079dfc27ec7e8192cc81085c3e"
PREFIX = "gcc-16.2.0/gcc/testsuite/g++.dg/"
GROUPS = (
    (r"cpp0x/(?:constexpr-fold|lambda/lambda-vla).*",11,()),
    (r"cpp1y/.*vla.*",14,()),
    (r"cpp1z/fold.*",17,()),
    (r"cpp2a/(?:consteval|constinit).*",20,()),
    (r"cpp23/consteval-if.*",23,()),
    (r"cpp26/consteval-block.*",26,()),
    (r"delayedfold/.*",17,("-fwrapv",)),
    (r"ext/(?:constexpr-vla|vla).*",20,()),
    (r"gomp/(?:lastprivate-1|omp-constexpr|private-1|target-lambda-2)",20,("-fopenmp",)),
    (r"reflect/(?:init|error|splice)[1-4]",26,("-freflection",)),
)
SKIP = re.compile(rb'^\s*#\s*include\s*"', re.M)
ICE = re.compile(rb"internal compiler error|Segmentation fault|No such file or directory|Killed signal|"
                 rb"unrecognized command-line option|please submit a full bug report",re.I)


def flags(key):
    require(re.fullmatch(r"[A-Za-z0-9][a-zA-Z0-9+/_.-]*\.C",key) and ".." not in key,"test name")
    if key.startswith("igcc/"):
        std,extra=23,("-fopenmp",) if key=="igcc/private.C" else ()
    else:
        (std,extra),=[(dialect,opts) for pattern,dialect,opts in GROUPS if re.fullmatch(pattern,key[:-2])]
    # Stable choices independent of directory order. No flags are executed from test comments.
    v=int(digest(key.encode())[:2],16)
    return [f"-std=gnu++{std}", ("-O0","-Og","-O2","-O0")[v%4],"-g" if v&4 else "-g0",
            "-fchecking=1" if v&8 else "-fchecking=0","-fdiagnostics-color=never",*extra]


def selected(archive):
    with archive.open("rb") as f:
        require(file_digest(f,"sha256").hexdigest()==GNU,"expected pristine GNU GCC 16.2")
    items={}
    with tarfile.open(archive,"r|xz") as src:
        for m in src:
            if not m.isfile() or not m.name.startswith(PREFIX) or not m.name.endswith(".C"):
                continue
            key=m.name[len(PREFIX):]
            if not any(re.fullmatch(p,key[:-2]) for p,_,_ in GROUPS):
                continue
            flags(key)
            require(key not in items and 0<m.size<512*1024,"test file")
            data=src.extractfile(m).read()
            if not SKIP.search(data):
                items[key]=data
    require(len(items)>180,"unexpected test count")
    return dict(sorted(items.items()))


def case(folder,key,data,spec,tool):
    src=folder/key
    src.parent.mkdir(parents=True, exist_ok=True)
    job=Job(folder,src,folder,flags(key),0)
    job.write(data)
    products={}
    diagnostics={}
    for name in ("exp2",*spec.sides,"count"):
        product,counts=invoke(spec,job,tool,name)
        require(product.status in (0,1) and (product.status==0)==bool(product.obj)
                and (not product.status or product.diagnostics) and not ICE.search(product.diagnostics),
                ("invalid reference or crash",key,name,product.status,product.diagnostics[-360:]))
        products[name]=product.signatures()
        diagnostics[name]=product.diagnostics
    fixed=("status","obj","deps")
    ref=products["exp2"]
    require(all(all(row[k]==ref[k] for k in fixed) for row in products.values()),
            ("changed status, object or dependencies",key))
    row=dict(source=digest(data),flags=job.flags,counters=counts,products=products)
    if len(set(diagnostics.values()))>1 or key=="cpp2a/consteval-prop11.C":
        # Preserve every transcript hash. Do not silently sort output in the
        # comparison. Re-run the unmodified compiler in fresh processes.
        repeats=[]
        baseline={diagnostics["exp2"]}
        for _ in range(32):
            control=job.direct(TOOL)
            sig=control.signatures()
            require(all(sig[k]==ref[k] for k in fixed) and not ICE.search(control.diagnostics),
                    ("unstable reference",key))
            repeats.append(sig)
            baseline.add(control.diagnostics)
        require(set(diagnostics.values())<=baseline,("new diagnostic transcript",key))
        lines={digest(b"".join(sorted(text.splitlines(keepends=True)))) for text in baseline}
        require(len(lines)==1,("reference messages differ in content",key))
        row.update(repeats=repeats,control_lines=lines.pop())
        print(key,"original diagnostic variants",len(baseline),flush=True)
    return row


def run(archive,tool,spec,out,extra):
    require(not out.exists(),"existing data")
    batch=selected(archive)
    require(not set(extra).intersection(batch),"duplicate name")
    print(len(batch),"GNU tests",len(extra),"custom tests",flush=True)
    result=dict(format=1,gnu=GNU,script=digest(Path(__file__).read_bytes()),inputs=spec.identities(),
                compiler=compiler(tool),reference=compiler(TOOL),cases={})
    with TemporaryDirectory() as tmp:
        folder=Path(tmp).resolve()
        for i,(key,data) in enumerate({**batch,**extra}.items()):
            result["cases"][key]=case(folder,key,data,spec,tool)
            if (i+1)%50==0:
                print(i+1,"complete",flush=True)
    print(Counter(i["products"]["exp2"]["status"] for i in result["cases"].values()),flush=True)
    save(out,result)
