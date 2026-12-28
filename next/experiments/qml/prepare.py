# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the stock Qt 6 generator unmodified. The input texts stay in a private directory."""
from argparse import ArgumentParser
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
from time import monotonic_ns
from xml.etree import ElementTree as ET

from inputs import HERE, PIN, START, END, check, digest, require
sys.path.insert(0, str(HERE.parent/"watch"))
from branch import Branch, Job, REFERENCE, compiler
from driver import ENV, TIMEOUT

GENERATOR = Path("/usr/lib/qt6/libexec/qmlcachegen")
IMPORTS = Path("/usr/lib/x86_64-linux-gnu/qt6/qml")
URI = "/qt-project.org/imports/QtQuick/Controls/Basic"
HEADER = b"#include <QtQml/qqmlprivate.h>\n"
QT = dict(ENV, LC_ALL="C.UTF-8", QML_DISABLE_DISK_CACHE="1")


def run(args, cwd):
    p = subprocess.run(args, cwd=cwd, env=QT, capture_output=True, timeout=TIMEOUT)
    require(not p.returncode, (args[0], p.returncode, p.stderr[-800:]))
    return p


def options(cwd, opt):
    flags = ["-std=c++17", opt, "-g0", "-fPIC", "-fdiagnostics-color=never",
             "-frandom-seed=igcc-controls"]
    for arg in shlex.split(run(["pkg-config", "--cflags", "Qt6Qml"], cwd).stdout.decode()):
        if re.fullmatch(r"-I/usr/[A-Za-z0-9_+/.-]+", arg):
            flags += ["-isystem", arg[2:]]
        else:
            require(re.fullmatch("-DQT_[A-Z0-9_]+", arg), arg)
            flags.append(arg)
    return flags


def generate(cwd, sources, count, opt):
    controls = check(sources)
    require(2 <= count <= len(controls), "size")
    flags = options(cwd, opt)
    resource = cwd/"controls.qrc"
    root = ET.Element("RCC")
    group = ET.SubElement(root, "qresource", prefix=URI)
    for name in controls:
        ET.SubElement(group, "file", alias=name).text = str(sources/name)
    ET.ElementTree(root).write(resource)
    tool = run([GENERATOR, "--version"], cwd).stdout.strip()
    require(tool == b"qmlcachegen 6.8.2", tool)
    info = dict(qt=tool.decode(), tool=digest(GENERATOR.read_bytes()), revision=PIN, flags=flags, files={})
    jobs = []
    for name in controls[:count]:
        src = sources/name
        out = cwd/(START+src.stem+END)
        path = URI+"/"+name
        start = monotonic_ns()
        p = run([GENERATOR, "--resource", resource, "--resource-path", path, "-I", IMPORTS,
                 "-o", out, src], cwd)
        elapsed = monotonic_ns() - start
        require(not p.stdout and not p.stderr, (name, p.stderr[:300]))
        data = out.read_bytes()
        pre = ("// "+path+"\n").encode()+HEADER
        require(data.startswith(pre) and len(pre) < len(data) < (8 << 20), out.name)
        info["files"][out.name] = dict(source=digest(src.read_bytes()), cpp=digest(data),
                                       ns=elapsed, cut=len(pre), size=len(data))
        jobs.append(Job(cwd, out, cwd, flags, len(pre), out.name+".o"))
    return info, jobs


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("sources", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--count", type=int, default=64)
    args = cli.parse_args()
    args.out.mkdir()
    info, jobs = generate(args.out.resolve(), args.sources.resolve(), args.count, "-O0")
    (args.out/"identity.json").write_text(json.dumps(info, indent=2)+"\n")
    print(len(jobs), "generated,", sum(x.source.stat().st_size for x in jobs), "bytes")
