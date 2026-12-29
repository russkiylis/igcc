#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Twelve real Qt translation units, one compiler at a time. No link or edit timing."""
from argparse import ArgumentParser
from pathlib import Path
from shlex import quote
import shutil
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic_ns

from common import Parser,REFERENCE,compiler,digest,initial,input_id,job,require,save
from driver import ENV
import qt_inputs as qt

PLAIN="23ee99bd47606689a0737c70b8a590d880ac1ce1cdb1af6da93821515998b331"
PUBLIC=Path("/usr/include/x86_64-linux-gnu/qt6")
MOC=Path("/usr/lib/qt6/libexec/moc")
ORDER=(
    ("plain","exp2","shared","independent"),
    ("exp2","independent","plain","shared"),
    ("independent","shared","exp2","plain"),
    ("shared","plain","independent","exp2"),
)
# Use the same definitions and paths for all four compilers. This standalone
# subset deliberately omits project-wide hardening and build-tree options.
DEFINES=tuple(("-D"+s) for s in """
QT_ASCII_CAST_WARNINGS QT_BUILDING_QT QT_BUILD_QUICKTEMPLATES2_LIB QT_CORE_LIB
QT_DEPRECATED_WARNINGS QT_EXPLICIT_QFILE_CONSTRUCTION_FROM_PATH QT_GUI_LIB
QT_LEAN_HEADERS=1 QT_MOC_COMPAT QT_NETWORK_LIB QT_NO_AS_CONST=1 QT_NO_CAST_FROM_ASCII
QT_NO_CAST_TO_ASCII QT_NO_EXCEPTIONS QT_NO_FOREACH QT_NO_FOREACH=1 QT_NO_JAVA_STYLE_ITERATORS
QT_NO_NARROWING_CONVERSIONS_IN_CONNECT QT_NO_QASCONST QT_NO_QEXCHANGE QT_NO_QSNPRINTF
QT_NO_QSNPRINTF=1 QT_OPENGL_LIB QT_QMLINTEGRATION_LIB QT_QMLMETA_LIB QT_QMLMODELS_LIB
QT_QMLWORKERSCRIPT_LIB QT_QML_LIB QT_QUICK_LIB QT_USE_QSTRINGBUILDER QuickTemplates2_EXPORTS
_GLIBCXX_ASSERTIONS _LARGEFILE64_SOURCE _LARGEFILE_SOURCE""".split())
FLAGS=("-std=gnu++17","-O0","-fPIC","-fvisibility=hidden","-fvisibility-inlines-hidden","-fno-exceptions")
MODULES=("QtQuickTemplates2","QtQuick","QtQmlModels","QtQml","QtQmlIntegration",
         "QtQmlMeta","QtQmlWorkerScript","QtOpenGL","QtGui","QtNetwork","QtCore")


def baseline(root,source):
    require(input_id(source/"cc1plus")==PLAIN,"original GCC 16.2")
    dest=root/"plain"
    dest.mkdir()
    shutil.copy2(source/"cc1plus",dest/"cc1plus")
    wrapper=dest/"g++"
    wrapper.write_text(f'#!/bin/sh\nexec {REFERENCE} -B{quote(str(dest)+"/")} "$@"\n')
    wrapper.chmod(0o700)
    require(compiler(wrapper)["cc1plus"]==PLAIN,"wrong GCC")
    return wrapper


def setup(root,args,doc):
    require(qt.checksum(args.source)==qt.SOURCE,"Qt inputs")
    private=args.private.resolve()/PUBLIC.relative_to("/")
    require((private/"QtQuickTemplates2/6.8.2/QtQuickTemplates2/private/qquickcontrol_p.h").is_file(),
            "missing private headers")
    files=root/"inputs"
    shutil.copytree(args.source,files)
    require(qt.checksum(files)==qt.SOURCE,"Qt copy")
    count=3 if args.mode=="pilot" else len(qt.UNITS)
    units=qt.UNITS[:count]
    spec_dir=Path("/usr/lib/x86_64-linux-gnu/qt6/mkspecs/linux-g++")
    require((spec_dir/"qplatformdefs.h").is_file(),"Qt platform definitions")
    folders=[files,PUBLIC,spec_dir]+[PUBLIC/n for n in MODULES]
    for name in MODULES:
        for top in (private,PUBLIC):
            d=top/name/"6.8.2"
            if d.is_dir():
                folders.extend([d,d/name])
    includes=[d for d in folders if d.is_dir()]
    # Qt's imported system headers have the same status as in our CMake builds.
    # The tested Qt sources themselves use a normal -I path. moc only accepts -I.
    mocflags=["-I"+str(d) for d in includes]
    pathflags=[flag for d in includes for flag in ("-I" if d==files else "-isystem",str(d))]
    dbg="-g" if args.profile=="debug" else "-g0"
    opts=[*FLAGS,dbg,*DEFINES]
    flags=[*opts,*pathflags]
    spec=files/"moc_predefs.h"
    spec.write_bytes(subprocess.check_output([REFERENCE,*flags,"-dM","-E","-x","c++","/dev/null"],
                                              cwd=files,env=ENV))
    moc=subprocess.check_output([MOC,"-v"],cwd=files,env=ENV,text=True).strip()
    require(moc.endswith("6.8.2"),"Qt moc version")
    generated={}
    for name in units:
        target="moc_"+name+"_p.cpp"
        cmd=[MOC,*DEFINES,*mocflags,"--include",spec.name,"-o",target,name+"_p.h"]
        subprocess.run(cmd,cwd=files,env=ENV,check=True,timeout=30)
        generated[name]=input_id(files/target)
    doc.update(units=units,moc=moc,generated=generated,predefs=input_id(spec),flags=opts,
               modules=MODULES,source=qt.SOURCE,revision=qt.REV,mode=args.mode,profile=args.profile,
               jobs=1,qt_inputs=input_id(Path(qt.__file__)))
    return [job(root,files/(n+".cpp"),flags) for n in units]


def once(tasks,drivers,side):
    start=monotonic_ns()
    setup_ns=memory=tokens=0
    if side=="shared":
        with Parser(tasks[0],drivers["independent"]) as p:
            require(not p.prefix_diagnostics,f"prefix warnings {p.prefix_diagnostics[-450:]}")
            setup_ns,memory,tokens=p.setup_ns,p.rss_kib,p.tokens
            products=[p.sibling(t.source) for t in tasks]
    else:
        products=[t.direct(drivers[side]) for t in tasks]
    wall=monotonic_ns()-start
    for task,result in zip(tasks,products,strict=True):
        if result.status:
            print(task.source.name,result.status,result.diagnostics[:650],flush=True)
        result.success()
    return dict(wall=wall,setup=setup_ns,rss_kib=memory,tokens=tokens,
                units=[p.elapsed for p in products]),products


def trial(root,args):
    tool=args.tool.resolve()
    doc=initial(tool,__file__)
    plain=baseline(root,args.plain)
    doc.update(plain=compiler(plain),times=[])
    drivers=dict(plain=plain,exp2=REFERENCE,independent=tool)
    tasks=setup(root,args,doc)
    order=ORDER[:1] if args.mode=="pilot" else ORDER
    if args.mode!="pilot":
        for side in ORDER[0]:
            once(tasks[:2],drivers,side)
    # Finish the timing screen before running detailed output checks. Only
    # record results after every timed object and depfile matched its control.
    for sides in order:
        products={}
        row={"order":sides}
        for k in sides:
            row[k],products[k]=once(tasks,drivers,k)
            print(k,f"{row[k]['wall']/1e9:.3f}",flush=True)
        signatures=[]
        for i,ref in enumerate(products["plain"]):
            require(not ref.diagnostics,f"warning: {ref.diagnostics[-400:]}")
            for k in sides:
                try:
                    products[k][i].check(ref)
                except ValueError:
                    print(k,tasks[i].source.name,"mismatch",flush=True)
                    raise
            signatures.append(ref.signatures())
        if "outputs" in doc:
            require(doc["outputs"]==signatures,"outputs changed between rounds")
        doc["outputs"]=signatures
        doc["times"].append(row)
    print("seconds",*(f"{k} {median(t[k]['wall'] for t in doc['times'])/1e9:.3f}" for k in ORDER[0]))
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("tool",type=Path)
    cli.add_argument("report",type=Path)
    for key in ("source","private","plain"):
        cli.add_argument("--"+key,type=Path,required=True)
    cli.add_argument("--mode",choices=("pilot","full"),default="pilot")
    cli.add_argument("--profile",choices=("lean","debug"),default="debug")
    args=cli.parse_args()
    require(not args.report.exists(),"existing output")
    with TemporaryDirectory() as d:
        data=trial(Path(d).resolve(),args)
    save(data,args.report)
