#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a removable lab6 runtime while preserving byte-identical lab5 inputs."""
from argparse import ArgumentParser
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
NEXT=HERE.parent
EXP=NEXT/"experiments"
sys.path.insert(0,str(EXP/"angle"))
import angle_build as angle
import plan_tool
from assemble import change,need

BASE=angle.assemble
VERSION="0.5.1~lab6"
POOL=EXP/"pool/pool.py"
REPORT=NEXT/"tools/session_report.py"


def plan(data):
    extended=angle.plan(data)
    regular,=[r for r in data.splitlines() if r.startswith(b"INNER = ")]
    extra,=[r for r in extended.splitlines() if r.startswith(b"INNER = ")]
    out=data.replace(regular,regular+b"\nANGLE_"+extra)
    out=change(out,b"def read_unit(row):",b"def read_unit(row, *, angles=False):")
    return change(out,b"inner = INNER.match(head)",b"inner = (ANGLE_INNER if angles else INNER).match(head)")


def planner(d):
    d=change(d,"def routes_for(common, debug):","def routes_for(common, debug, *, angles=False):")
    d=change(d,'arguments=[driver,"-o",out,"-c",str(src)]))',
             'arguments=[driver,"-o",out,"-c",str(src)]), angles=angles)')
    d=change(d,"minimum, *, guards=False):","minimum, *, guards=False, angles=False):")
    d=change(d,"choices(common,debug,routes_for)",
             "choices(common,debug,lambda c,d: routes_for(c,d,angles=angles))")
    return change(d,"task,pair = routes_for(common,debug)","task,pair = routes_for(common,debug,angles=angles)")


def editor(d):
    d=change(d,"    guards = False\n","    guards = False\n    angles = False\n")
    return change(d,"guards=self.slots.guards)","guards=self.slots.guards, angles=self.slots.angles)")


def session(d):
    d=change(d,BASE.VERSION,VERSION)
    d=change(d,'                    report["steps"].append(result)',
             '''                    if edit and opts.trim:
                        from trim import compact
                        result["trimmed"] = compact(slots)
                    report["steps"].append(result)''')
    d=change(d,'        cli.add_argument("--guards",',
             '''        cli.add_argument("--trim", action="store_true",
                         help="release inactive duplicates of shared parsers before each prompt")
        cli.add_argument("--angles", action="store_true",
                         help="try a literal #include <...> after #pragma once in a sibling .h")
        cli.add_argument("--extra-parsers", type=int, default=0, choices=range(9), metavar="0..8",
                         help="extra idle parsers after the initial build (increases RAM usage)")
        cli.add_argument("--guards",''')
    d=change(d,'            workers, database = editor.Slots, editor.Index',
             '''            report["angles"] = opts.angles
            report["extra_parsers"] = opts.extra_parsers
            report["trim"] = opts.trim
            workers, database = editor.Slots, editor.Index
            if opts.extra_parsers:
                from extra import extend
                workers = extend(editor, opts.extra_parsers)''')
    d=change(d,'                workers, database = retained.extension(editor, selected)',
             '''                from types import SimpleNamespace
                pool = SimpleNamespace(Lane=editor.Lane, Slots=workers, Index=database)
                workers, database = retained.extension(pool, selected)''')
    return change(d,"            slots.guards = opts.guards",
                  "            slots.guards = opts.guards\n            slots.angles = opts.angles")


def preflight():
    s=plan_tool.source().decode().replace("lab5","lab6")
    s=change(s,"guards=False,keep=None):","guards=False,keep=None,angles=False):")
    s=change(s,"minimum,guards=guards)","minimum,guards=guards,angles=angles)")
    s=change(s,"dict(format=2,guards=guards,keep=retention,",
             "dict(format=3,guards=guards,angles=angles,keep=retention,")
    s=change(s,'    cli.add_argument("--guards",',
             '''    cli.add_argument("--angles",action="store_true",help="estimate with the --angles edit option")
    cli.add_argument("--guards",''')
    s=change(s,"opts.assume_igxx,opts.guards,opts.keep)","opts.assume_igxx,opts.guards,opts.keep,opts.angles)")
    return change(s,'    if data["guards"]:',
                  '''    if data["angles"]:
        out.append(lang("Angle includes enabled","Включён разбор #include <...>"))
    if data["guards"]:''').encode()


def reporter():
    s=REPORT.read_text()
    need(s.count('"0.5.1~lab5")')==2,"version checks")
    s=s.replace('"0.5.1~lab5")','"0.5.1~lab5", "0.5.1~lab6")')
    s=change(s,'extended = has_option and data["version"] == "0.5.1~lab5"',
             '''extended = has_option and data["version"] in ("0.5.1~lab5", "0.5.1~lab6")
    wide = has_option and data["version"] == "0.5.1~lab6"
    check(all((name in data) == wide for name in ("angles", "extra_parsers", "trim")))
    if wide:
        check(type(data["angles"]) is type(data["trim"]) is bool and integer(data["extra_parsers"]) <= 8)
        for step in data["steps"]:
            check(("trimmed" in step) == data["trim"])
            if data["trim"]:
                check(integer(step["trimmed"]) < data["jobs"] + data["extra_parsers"])''')
    s=change(s,'    if extended:\n        total.update(',
             '    if wide:\n        total.update(angles=data["angles"], extra_parsers=data["extra_parsers"], trim=data["trim"])\n'
             '        if data["trim"]:\n            total["trimmed"] = sum(s["trimmed"] for s in data["steps"])\n'
             '    if extended:\n        total.update(')
    return change(s,'        title += "   --guards"',
                  '''        title += "   --guards"
    if total.get("angles"):
        title += "   --angles"
    if total.get("trim"):
        title += "   --trim"
    if total.get("extra_parsers"):
        title += f"   --extra-parsers {total['extra_parsers']}"''').encode()


def contents():
    data=BASE.contents()
    data["plan.py"]=plan(data["plan.py"])
    data["trim.py"]=(EXP/"angle/trim.py").read_bytes()
    part=BASE.extract(POOL.read_text(),"def run(lib, argv):")
    data["extra.py"]=part[part.index("# SPDX"):].encode()
    for name,fn in (("session.py",session),("planner.py",planner),("editor.py",editor)):
        data[name]=fn(data[name].decode()).encode()
    for name,v in data.items():
        if name.endswith(".py"):
            compile(v,name,"exec")
    return data


def tools():
    scripts={"igcc-lab-plan":preflight(),"igcc-lab-report":reporter()}
    for name,v in scripts.items():
        compile(v,name,"exec")
    return scripts


def stage(folder,programs):
    for base,entries in ((folder,contents()),(programs,tools())):
        need(not base.exists() and not base.is_symlink(),"use new output folders")
        base.mkdir(mode=0o755)
        for name,src in entries.items():
            f=base/name
            with f.open("xb") as stream:
                stream.write(src)
            f.chmod(0o755 if base==programs or name in BASE.DRIVERS else 0o644)


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("lib",type=Path)
    p.add_argument("tools",type=Path)
    opts=p.parse_args()
    stage(opts.lib,opts.tools)
