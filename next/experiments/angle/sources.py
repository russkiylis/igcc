# SPDX-License-Identifier: GPL-3.0-or-later
"""Extract the complete upstream directory for every comparison."""
from hashlib import file_digest
import json
from pathlib import Path
import shutil
import tarfile

from survey import HERE, DIRECTORY, REPORT, old, need, verify, digest

STATE="changestatecommand.cpp"
TEXT="debugoutputcommand.cpp"
KEYS=[STATE,TEXT,STATE,TEXT]
OBSERVED=[[-1,8],[-2,8],[-2,3],[-3,3],[-3,7]]


def extract(archive,src):
    with archive.open("rb") as f:
        need(file_digest(f,"sha256").hexdigest()==old.ARCHIVE_SHA,"source identity")
    src.mkdir()
    prefix=old.TREE+DIRECTORY+"/"
    with tarfile.open(archive,"r|gz") as tar:
        for member in tar:
            if not member.name.startswith(prefix) or member.isdir():
                continue
            name=Path(member.name[len(prefix):])
            need(not name.is_absolute() and ".." not in name.parts and member.isreg()
                 and 0<member.size<2**20,"source path")
            out=src/name
            out.parent.mkdir(parents=True,exist_ok=True)
            with out.open("xb") as f:
                f.write(tar.extractfile(member).read())
    pinned=json.loads(REPORT.read_bytes())
    verify(pinned)
    selected=[Path(s).relative_to(DIRECTORY) for s in pinned["commands"]]
    need(len(selected)==18 and all((src/k).is_file() for k in selected),"missing source")
    (src/"group.cmake").write_text("target_sources(commands PRIVATE\n"+
              "".join("    "+str(k)+"\n" for k in selected)+")\n")
    need((src/"CMakeLists.txt").read_text().strip()=="include(QmlPuppetCommunication.cmake)",
         "changed build file")
    shutil.copyfile(HERE/"project.cmake",src/"CMakeLists.txt")
    shutil.copyfile(HERE/"probe.cpp",src/"probe.cpp")
    return {str(p.relative_to(src)):digest(p.read_bytes()) for p in sorted(src.rglob("*")) if p.is_file()}


def modifications(src):
    clean={k:(src/"commands"/k).read_bytes() for k in (STATE,TEXT)}
    changes=[]
    for name,i in zip(KEYS,(2,3,3,7),strict=True):
        before,after=((b"m_stateInstanceId(-1)",b"m_stateInstanceId(-%d)"%i) if name==STATE else
                      (b"return m_text;",b"return m_text.left(%d);"%i))
        need(clean[name].count(before)==1,"changed method")
        changes.append((name,clean[name].replace(before,after)))
    return clean,changes
