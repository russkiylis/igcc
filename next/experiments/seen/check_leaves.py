#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the small production-style patch alone, without counters or switches."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory

from separate import driver
from gxx_seen import EXTRA
from gxx_cases import GNU, ICE, TOOL, compiler, digest, flags, require, selected, Job, save


def verify(job,tools):
    products={}
    texts={}
    for name,tool in tools.items():
        p=job.direct(tool)
        require(p.status in (0,1) and bool(p.obj)==(p.status==0) and (not p.status or p.diagnostics)
                and not ICE.search(p.diagnostics), ("invalid compilation",job.source.name,name,p.diagnostics[-136:]))
        products[name]=p.signatures()
        texts[name]=p.diagnostics
    row=dict(products=products)
    key=job.source.name
    if len(set(texts.values()))>1 or key in {"consteval-prop11.C","consteval-prop3.C",
                                            "consteval-prop8.C","consteval-prop9.C"}:
        # Byte-for-byte observations only. A repeated baseline is required for
        # any output outside the first reference run. Keep differences visible.
        controls=[]
        seen={texts["exp2"]}
        for _ in range(32):
            p=job.direct(TOOL)
            require(not ICE.search(p.diagnostics),"reference error")
            controls.append(p.signatures())
            seen.add(p.diagnostics)
        require(set(texts.values())<=seen,("new diagnostic",key))
        lines={digest(b"".join(sorted(t.splitlines(keepends=True)))) for t in seen}
        require(len(lines)==1,("different messages",key))
        row.update(repeats=controls,control_lines=lines.pop())
    require(all(s[k]==products["exp2"][k] for k in ("status","obj","deps")
                for s in [*products.values(),*row.get("repeats",())]),("artifact mismatch",key))
    return row


def check(opt,root):
    tools={"exp2":TOOL,"original":driver(root,"0",opt.old),"leaves":driver(root,"1",opt.new)}
    inputs=selected(opt.archive)
    report=dict(format=1,script=digest(Path(__file__).read_bytes()),gnu=GNU,
                compiler={name:compiler(tool) for name,tool in tools.items()},cases={})
    for k,src in {**inputs,**EXTRA}.items():
        f=root/k
        f.parent.mkdir(exist_ok=True,parents=True)
        job=Job(root,f,root,flags(k),0)
        job.write(src)
        report["cases"][k]=dict(verify(job,tools),source=digest(src),flags=job.flags)
    return report


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for field in ("old","new","archive","out"):
        cli.add_argument(field,type=Path)
    opt=cli.parse_args()
    require(not opt.out.exists(),"existing report")
    with TemporaryDirectory() as tmp:
        report=check(opt,Path(tmp).resolve())
    print("checked",len(report["cases"]),"templates, VLAs, immediate functions and reflection")
    print("repeated controls",[k for k,r in report["cases"].items() if "repeats" in r])
    save(opt.out,report)
