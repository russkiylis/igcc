#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Collect the matching GCC distribution, native units and profiles, offline."""
from argparse import ArgumentParser
from hashlib import file_digest
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from assemble_lab import angle, BASE, HERE, VERSION, NEXT, EXP, REPORT, POOL, need

REPO=angle.ROOT
NAME="igcc-lab_"+VERSION+"_amd64"
PUBLIC=NAME.replace("~",".")
SOURCENAME=PUBLIC+"_source"
EPOCH=1798588800
DATA={
    "distfiles/gcc-16.2.0.tar.xz":"e6738e29597f733270731aa90600f37ffdc045079dfc27ec7e8192cc81085c3e",
    "profiles/compiler.profdata":"87904096c106a59b455a4ff554d9f1beaf7a67fb0035c4f60124d661c04355c4",
    "profiles/cc1plus.fdata":"de7c2ef34182d7cf4643ae33687acf679ab739e9d0f561ac0156c434e36156d6",
    "profiles/editor.fdata":angle.PROFILE,
}


def sha(p):
    need(p.is_file() and not p.is_symlink(),"expected regular input "+str(p))
    with p.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def files():
    pins=(NEXT/"patches/after.sha256").read_text().splitlines()
    units=[]
    for line in pins:
        h,name=line.split()
        need(not Path(name).is_absolute() and ".." not in Path(name).parts,"unsafe unit path")
        path=REPO/"compiler/exp2"/name
        need(sha(path)==h,"exp2 source")
        units.append(path)
    lab=list((REPO/"compiler/lab5").rglob("*.cc"))
    need(len(lab)==9,"unexpected native sources")
    inputs=[
        *units,*lab,angle.HEADER,*[REPO/p for p in angle.SUPPORT],
        *BASE.stage.RUNTIME_FILES.values(),*BASE.EXTRA.values(),POOL,REPORT,
        *[REPO/f for f in ("COPYING","NOTICE.md","LICENSE")],
        *[NEXT/f for f in ("BUILD.md","lab/README.md","lab/prepare","tools/tune","tools/train",
                            "tools/standard.cc","tools/plan_report.py","launch/client.c","launch/igcc-lab",
                            "debug/stage.py","headers/assemble.py","headers/plan_tool.py",
                            "experiments/layout/optimize")],
        *[NEXT/"patches"/f for f in ("before.sha256","amd64-options.patch","amd64-scan.patch",
                     "memory.patch","pch-close.patch","refill.patch","visibility.patch")],
        *[EXP/"angle"/f for f in ("build","angle_build.py","test_angle.py","trim.py")],
        *[HERE/f for f in ("assemble_lab.py","package","bundle.py","test_lab.py","README.md")],
    ]
    paths={str(p.relative_to(REPO)):p for p in inputs}
    paths["rebuild"]=(HERE/"rebuild" if (HERE/"rebuild").exists() else REPO/"rebuild")
    need(all(not p.is_symlink() and p.is_file() and p.resolve().is_relative_to(REPO)
             for p in paths.values()),"missing recipe file")
    return paths


def signature(sums):
    return "".join(d+"  "+name+"\n" for name,d in sorted(sums.items()))


def stage(root,base,profile,binary):
    root.mkdir()
    entries=files()
    need(not set(entries).intersection(DATA),"source overlap")
    for name,h in DATA.items():
        p=profile if name=="profiles/editor.fdata" else base/name
        need(sha(p)==h,"different "+name)
        entries[name]=p
    for name,src in entries.items():
        dest=root/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,dest)
        dest.chmod(0o755 if name=="rebuild" else 0o644)
    (root/"binary.sha256").write_text(signature({NAME+".deb":sha(binary)}))
    sums={str(p.relative_to(root)):sha(p) for p in root.rglob("*") if p.is_file()}
    (root/"SHA256SUMS").write_text(signature(sums))
    return sums


def archive(base,profile,out):
    os.umask(0o022)
    need(os.geteuid()!=0 and out.is_dir(),"non-root build directory")
    binary=out/(NAME+".deb")
    need((out/(binary.name+".sha256")).read_text()==signature({binary.name:sha(binary)}),"binary digest")
    result=out/(SOURCENAME+".tar.xz")
    checksum=out/(result.name+".sha256")
    need(all(not f.exists() and not f.is_symlink() for f in (result,checksum)),"new output required")
    with TemporaryDirectory(dir=out) as tmp:
        work=Path(tmp)
        stage(work/SOURCENAME,base,profile,binary)
        temp=work/result.name
        subprocess.run(["tar","--sort=name","--owner=0","--group=0","--numeric-owner",
                        "--mtime=@"+str(EPOCH),"-I","xz -T2 -2","-cf",temp,SOURCENAME],
                       cwd=work,env=dict(os.environ,LC_ALL="C"),check=True)
        temp.rename(result)
    checksum.write_text(signature({result.name:sha(result)}))
    print(checksum.read_text(),end="")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("base",type=Path)
    p.add_argument("profile",type=Path)
    p.add_argument("out",type=Path)
    options=p.parse_args()
    archive(options.base,options.profile,options.out.resolve())
