#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage twelve pinned, unchanged Qt Quick Templates C++ inputs. Qt files stay local."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import re
import subprocess

REV="75534f3e7fff24ed7ccb364e2ed9950a73da879f"
BASE="src/quicktemplates"
SOURCE="adeb4cc52813d384998a949173565ead8e8a86ba971f07b18eb4d427cb046f94"
UNITS=tuple("""qquickabstractbutton qquickbusyindicator qquickmenuseparator qquickpageindicator
qquickpane qquickprogressbar qquickrangeslider qquickscrollbar
qquickscrollindicator qquickslider qquickspinbox qquicktoolseparator""".split())
CPP={n+".cpp" for n in UNITS}


def checksum(folder):
    h=sha256()
    entries=set()
    for item in sorted(folder.iterdir()):
        if item.is_symlink() or not item.is_file() or not (
             re.fullmatch(r"[A-Za-z0-9_]+[.]h",item.name) or item.name in CPP):
            raise ValueError("unexpected input")
        h.update(item.name.encode()+b"\0"+sha256(item.read_bytes()).digest())
        entries.add(item.name)
    required=CPP|{n+"_p.h" for n in UNITS}
    if not required<=entries:
        raise ValueError("missing source or header")
    return h.hexdigest()


def stage(git,out):
    cmd=["git","--no-replace-objects","--git-dir",str(git)]
    listing=subprocess.check_output([*cmd,"ls-tree","-z",REV+":"+BASE])
    out.mkdir(mode=0o700)
    for entry in listing.rstrip(b"\0").split(b"\0"):
        meta,file=entry.split(b"\t",1)
        mode,kind,oid=meta.split()
        name=file.decode()
        if not (name in CPP or re.fullmatch(r"[A-Za-z0-9_]+[.]h",name)):
            continue
        if mode!=b"100644" or kind!=b"blob" or not re.fullmatch(rb"[a-f0-9]{40}",oid):
            raise ValueError("expected regular blob")
        data=subprocess.check_output([*cmd,"cat-file","blob",oid])
        with (out/name).open("xb") as f:
            f.write(data)
    sig=checksum(out)
    if sig!=SOURCE:
        raise ValueError("changed inputs "+sig)
    print(len(list(out.iterdir())),sig)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("git",type=Path)
    cli.add_argument("output",type=Path)
    args=cli.parse_args()
    stage(args.git,args.output)
