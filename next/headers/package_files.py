#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare both published lab5 archives with the tested compiler and reviewed sources."""
from argparse import ArgumentParser
from hashlib import md5
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tarfile

import assemble
import plan_tool
from assemble import HERE, NEXT, VERSION, need
from deb_files import ar, members, digest, file_sha, LIB, DOC, CLIENT

REPO=NEXT.parent
RESULTS=HERE/"results"
NAME="igcc-lab_"+VERSION+"_amd64"
PUBLIC=NAME.replace("~",".")
EXPECTED={
    "usr/bin/igcc-lab-plan": digest(plan_tool.source()),
    "usr/bin/igcc-lab-report": file_sha(NEXT/"tools/session_report.py"),
    "usr/bin/igcc-lab": file_sha(NEXT/"launch/igcc-lab"),
    DOC+"README.md": file_sha(HERE/"README.md"),
    **{DOC+f: file_sha(REPO/f) for f in ("COPYING", "NOTICE.md")},
    DOC+"bench.md": file_sha(NEXT/"lab/README.md"),
    **{LIB+k: v for k,v in assemble.hashes().items()},
}


def release_source(name):
    # These files have evolved independently since lab5. Keep the release
    # manifest unchanged, and verify its original bytes in the archived tree.
    if name in {"src/igcc.c", "next/packaging/igcc.1"}:
        return HERE/"compat/lab5"/name
    return REPO/name


def metadata():
    release=json.loads((RESULTS/"package.json").read_bytes())
    image=json.loads((RESULTS/"identity.json").read_bytes())["image"]
    base=json.loads((NEXT/"debug/results/identity.json").read_bytes())
    need(release["version"]==VERSION and release["cc1plus"]==image["compiler"]
         and release["runtime"]==image["runtime"]==assemble.hashes()
         and image["client"]==base["client"] and image["profile"]==base["editor_fdata"],
         "deployed tools must be the tools measured in this study")
    need(set(release["assets"])=={PUBLIC+".deb", PUBLIC+"_source.tar.xz"} and
         all(len(h)==64 and int(h,16)>0 for h in release["assets"].values()), "asset metadata")
    for filename, signature in release["files"].items():
        need(file_sha(release_source(filename))==signature, "different source "+filename)
    need({"next/headers/"+p for p in ("merge.py","package","assemble.py","README.md",
            "source","rebuild","build","plan_tool.py","test_headers.py","guarded","filter.py")} |
         {str(p.relative_to(REPO)) for p in (*assemble.stage.RUNTIME_FILES.values(),
                                             *assemble.EXTRA.values())} |
         {"next/experiments/"+p for p in ("notices/define.inc","notices/notice.inc",
              "notices/generate.py","guarded/guarded.mk","guarded/cpp.mk",
              "qtguards/rebase.py","layout/optimize","dwarf/build","dwarf/dwarf.mk")} |
         {"next/tools/plan_report.py","next/tools/session_report.py","next/launch/client.c","next/launch/igcc-lab","next/lab/prepare",
          "next/debug/package","next/debug/test_runtime.py","next/debug/stage.py","next/editor/build",
          "COPYING","NOTICE.md","LICENSE"} <= set(release["files"]), "incomplete recipe")
    return {**base, **release}


def binary(deb, identity):
    names = subprocess.check_output(["ar", "t", str(deb)]).decode().splitlines()
    need(names == ["debian-binary", "control.tar.xz", "data.tar.xz"]
         and ar(deb, "debian-binary") == b"2.0\n", "deb members")
    with tarfile.open(fileobj=BytesIO(ar(deb, names[1])), mode="r:xz") as t:
        control = {str(p): data.decode() for p, _, data in members(t)}
    need(set(control) == {"control", "md5sums"}, "unexpected control scripts")
    meta = control["control"].splitlines()
    for line in ("Package: igcc-lab", "Version: "+VERSION, "Architecture: amd64",
                 "Depends: igcc (= 0.5.0~exp2), python3 (>= 3.11), libc6 (>= 2.34), libssl3t64, cmake (>= 3.20), ninja-build"):
        need(meta.count(line) == 1, "package metadata")
    files = {}
    checks = {}
    with tarfile.open(fileobj=BytesIO(ar(deb, names[2])), mode="r:xz") as t:
        for path, mode, data in members(t):
            key = str(path)
            need(mode == (0o755 if path.name in ("cc1plus", "cxx", "nested", "guarded", "igcc-lab", "igcc-lab-launch", "igcc-lab-plan", "igcc-lab-report") else 0o644),
                 "mode "+key)
            files[key] = digest(data)
            checks[key] = md5(data, usedforsecurity=False).hexdigest()
            if key == DOC+"build-info":
                info = data.decode().splitlines()
    rows = [line.split("  ",1) for line in control["md5sums"].splitlines()]
    need(len(rows)==len(checks) and {k:v for v,k in rows}==checks,"Debian file manifest")
    need(files.keys() == {*EXPECTED, CLIENT, DOC+"copyright", DOC+"build-info", LIB+"cc1plus"}, "installed paths")
    for k, expected in EXPECTED.items():
        need(files[k] == expected, "installed contents "+k)
    need(files[LIB+"cc1plus"] == identity["cc1plus"], "installed compiler")
    need(files[CLIENT] == identity["client"], "launcher")
    need(info[:3]==["igcc-lab "+VERSION, "GNU GCC 16.2.0",
                     "amd64 PGO ThinLTO LLVM BOLT 19 --lite with the lab3 hot-function profile"],"build recipe")
    for k in ("cc1plus", *assemble.hashes()):
        need(info.count(files[LIB+k]+"  "+k) == 1, "build info")
    need(info.count(identity["reference"]+"  igcc-16-cc1plus") == 1, "base engine")
    for k in (CLIENT, "usr/bin/igcc-lab", "usr/bin/igcc-lab-plan", "usr/bin/igcc-lab-report"):
        need(info.count(files[k]+"  "+Path(k).name) == 1, "client digest")
    print(len(files), "installed files checked")


def source_names(identity):
    # One checked-in file moves to the top of the source archive. Three source
    # tarballs, four feedback profiles and two manifests are also distributed.
    names=set(identity["files"])
    names.remove("next/headers/rebuild")
    return names | {
        "rebuild","binary.sha256","base-versions.txt","distfiles/gcc-16.2.0.tar.xz",
        "distfiles/libjsoncpp_1.9.6.orig.tar.gz","distfiles/libpng1.6_1.6.48.orig.tar.gz",
        "profiles/compiler.profdata","profiles/cc1.fdata","profiles/cc1plus.fdata","profiles/editor.fdata",
    }


def sources(src, identity):
    sources = {}
    hashes = {}
    meta = {}
    with tarfile.open(src, mode="r|xz") as t:
        for path, _, data in members(t):
            rel = path.relative_to(PUBLIC+"_source")
            key = str(rel)
            if key in ("SHA256SUMS", "binary.sha256"):
                meta[key] = data.decode()
            if key != "SHA256SUMS":
                hashes[key] = digest(data)
            need(rel.parts and (rel.parts[0] in ("next","src","profiles","distfiles")
                 or key in ("COPYING","LICENSE","NOTICE.md","rebuild","SHA256SUMS","binary.sha256","base-versions.txt")),
                 "unexpected source input "+key)
            if rel.parts[0] == "next" or key in ("COPYING", "LICENSE", "NOTICE.md", "rebuild") \
                    or rel.parts[0] == "src":
                name = "next/headers/rebuild" if key == "rebuild" else key
                need(file_sha(release_source(name)) == digest(data), "source mismatch "+key)
                sources[name] = hashes[key]
    records = [s.split("  ./", 1) for s in meta["SHA256SUMS"].splitlines()]
    need(len(records) == len(hashes) and {k: v for v, k in records} == hashes, "source manifest")
    need(meta["binary.sha256"] == identity["assets"][PUBLIC+".deb"]+"  "+NAME+".deb\n", "unpaired source")
    need(set(hashes)==source_names(identity), "unexpected source inventory")
    need(hashes["distfiles/libpng1.6_1.6.48.orig.tar.gz"] ==
         "b17e99026055727e8cba99160c3a9a7f9af788e9f786daeadded5a42243f1dd0"
         and hashes["distfiles/libjsoncpp_1.9.6.orig.tar.gz"] ==
         "f93b6dd7ce796b13d02c108bc9f79812245a82e577581c4c9aabe57075c90ea2", "training source files")
    need(hashes["distfiles/gcc-16.2.0.tar.xz"] ==
         "e6738e29597f733270731aa90600f37ffdc045079dfc27ec7e8192cc81085c3e"
         and hashes["profiles/cc1plus.fdata"] == identity["fdata"]
         and hashes["profiles/editor.fdata"] == identity["editor_fdata"]
         and hashes["profiles/compiler.profdata"] == identity["profdata"], "base materials")
    need(identity["files"]==sources, "different recipe or source manifest")
    print(len(hashes),"source inputs checked")


def verify_assets(directory):
    identity = metadata()
    need(set(identity["assets"])=={PUBLIC+".deb",PUBLIC+"_source.tar.xz"},"missing asset")
    for key, expected in identity["assets"].items():
        p = directory/key
        need(file_sha(p) == expected and (directory/(key+".sha256")).read_text() ==
             expected+"  "+key+"\n", "release digest "+key)
    binary(directory/(PUBLIC+".deb"), identity)
    sources(directory/(PUBLIC+"_source.tar.xz"), identity)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    verify_assets(cli.parse_args().directory.absolute())
