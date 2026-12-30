#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the Debian control archive, exact payload and corresponding sources."""
from argparse import ArgumentParser
from hashlib import md5
from io import BytesIO
import json
from pathlib import Path,PurePosixPath
import subprocess
import sys
import tarfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
sys.path.insert(0,str(HERE.parent))
import verify_index as index
from verify_index import need,sha,digest,BIN

NAME="igcc-archive"
STEM=NAME+"_0.5.1.ar1_amd64"
TOP=NAME+"-0.5.1-ar1"
DEB=STEM+".deb"
SOURCE=STEM+"_source.tar.xz"
DOC="usr/share/doc/"+NAME+"/"
SHARE="usr/share/"+NAME+"/"
BINPATH="usr/bin/"+NAME
FILES=[index.b.CODE,ROOT/"COPYING",ROOT/"LICENSE",HERE.parent/"archive.cmake",
       *(HERE/k for k in ("igcc-archive.cmake","create","README.md","build"))]
RESULT=HERE/"results.json"


def hashes():
    return {str(p.relative_to(ROOT)):sha(p) for p in FILES}


def members(data):
    result={}
    with tarfile.open(fileobj=BytesIO(data),mode="r:xz") as archive:
        for ent in archive:
            p=PurePosixPath(ent.name)
            need(not p.is_absolute() and ".." not in p.parts and ent.uid==ent.gid==0
                 and ent.mtime==1798588800,"entry identity")
            if ent.isdir():
                need(ent.mode==0o755,"directory permissions")
                continue
            need(ent.isreg() and 0<ent.size<2<<20 and str(p) not in result,"archive entry")
            result[str(p)]=(ent.mode,archive.extractfile(ent).read())
    return result


def inspect(folder):
    deb=folder/DEB
    files={k:sha(folder/k) for k in (DEB,SOURCE)}
    for k,h in files.items():
        need((folder/(k+".sha256")).read_bytes()==(h+"  "+k+"\n").encode(),"digest file")
    raw=(folder/SOURCE).read_bytes()
    records=members(raw)
    source=hashes()
    text="".join(h+"  "+k+"\n" for k,h in source.items()).encode()
    need(records.pop(TOP+"/SHA256SUMS")== (0o644,text),"source manifest")
    need(records=={TOP+"/"+k:(0o644,(ROOT/k).read_bytes()) for k in source},"source bytes")

    def read(name):
        return subprocess.check_output(["ar","p",deb,name])
    need(subprocess.check_output(["ar","t",deb]).splitlines()==[
        b"debian-binary",b"control.tar.xz",b"data.tar.xz"] and read("debian-binary")==b"2.0\n","deb")
    control=members(read("control.tar.xz"))
    need(set(control)=={"control","md5sums"} and all(mode==0o644 for mode,_ in control.values()),
         "install hooks or configuration")
    fields=control["control"][1].decode().splitlines()
    for line in ("Package: igcc-archive","Version: 0.5.1~ar1","Architecture: amd64",
                 "Depends: binutils, libc6 (>= 2.34), libgcc-s1, libstdc++6 (>= 14)"):
        need(fields.count(line)==1,"control fields")
    actual=members(read("data.tar.xz"))
    directories={p for name in actual for p in PurePosixPath(name).parents if str(p)!="."}
    total=sum((len(raw)+1023)//1024 for _,raw in actual.values())+len(directories)
    need([line for line in fields if line.startswith("Installed-Size:")]==
         ["Installed-Size: "+str(total)],"logical installed size")
    expected={
        DOC+"COPYING":(ROOT/"COPYING").read_bytes(),
        DOC+"README.md":(HERE/"README.md").read_bytes(),
        DOC+"source.tar.xz":raw,
        SHARE+"archive.cmake":(HERE.parent/"archive.cmake").read_bytes(),
        SHARE+"igcc-archive.cmake":(HERE/"igcc-archive.cmake").read_bytes(),
        SHARE+"create":(HERE/"create").read_bytes(),
    }
    need(set(actual)=={*expected,BINPATH,DOC+"copyright"} and
         digest(actual[BINPATH][1])==BIN and b"GPL-3.0-or-later" in actual[DOC+"copyright"][1],
         "binary or unexpected files")
    need(all(actual[k][1]==data for k,data in expected.items()),"installed helper")
    need(all(mode==(0o755 if k in (BINPATH,SHARE+"create") else 0o644)
             for k,(mode,data) in actual.items()),"installed permissions")
    md5s="".join(md5(actual[k][1]).hexdigest()+"  "+k+"\n" for k in sorted(actual))
    need(control["md5sums"][1]==md5s.encode(),"file digests")
    return dict(assets=files,source=source,files={k:digest(data) for k,(_,data) in actual.items()})


def verify(obj):
    data=obj["package"]
    need(obj["format"]==1 and obj["scripts"]=={f:sha(HERE/f) for f in ("verify.py","prove.py")}
         and data["assets"]==obj["rebuilt"] and set(data["assets"])=={DEB,SOURCE}
         and all(index.v.sha(v) for v in data["assets"].values()),"release artifacts")
    need(data["source"]==hashes() and data["files"][BINPATH]==BIN and
         data["files"][DOC+"source.tar.xz"]==data["assets"][SOURCE] and
         data["files"][DOC+"COPYING"]==sha(ROOT/"COPYING") and
         data["files"][DOC+"README.md"]==sha(HERE/"README.md") and
         data["files"][SHARE+"archive.cmake"]==sha(HERE.parent/"archive.cmake") and
         data["files"][SHARE+"igcc-archive.cmake"]==sha(HERE/"igcc-archive.cmake") and
         data["files"][SHARE+"create"]==sha(HERE/"create") and
         set(data["files"])=={BINPATH,DOC+"COPYING",DOC+"README.md",DOC+"copyright",DOC+"source.tar.xz",
                              SHARE+"archive.cmake",SHARE+"igcc-archive.cmake",SHARE+"create"},"contents")
    for key,rows in obj["builds"].items():
        need(key in ("gcc14","gcc16","igcc16") and set(rows)=={"stock","strict","response","normal"}
             and all(a==rows["stock"] for a in rows.values()),"CMake trial order or result")
        seq=rows["stock"]
        need(len(seq)==3 and all(all(index.v.sha(v) for v in step.values()) and set(step)=={"lib","app"}
             for step in seq) and all(len({row[k] for row in seq})==3 for k in ("lib","app")),
             "unchanged file across edits")
    need(set(obj["builds"])=={"gcc14","gcc16","igcc16"},"compiler variants")
    need(obj["direct"]==["append","empty","existing","lto","strict","response"],"direct jobs")
    print("Verified 8 installed files, source rebuild and 36 linked program builds")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--folder",type=Path)
    options=p.parse_args()
    doc=json.loads(RESULT.read_text())
    verify(doc)
    if options.folder:
        need(inspect(options.folder)==doc["package"],"different downloaded artifacts")
