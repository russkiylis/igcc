#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tiny standalone GNU assembler probe. All writes stay inside a disposable directory."""
from argparse import ArgumentParser
from contextlib import chdir
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


class Failure(ValueError):
    pass


def require(ok,label):
    if not ok:
        raise Failure(label)


def command(env,args,stage):
    done = subprocess.run(args,stdin=subprocess.DEVNULL,capture_output=True,timeout=30,env=env)
    require(done.returncode==0 and not done.stderr,stage)
    return done.stdout


def names(raw):
    """Only the simple Make syntax and names used by these test fixtures."""
    line = raw.replace(b"\\\n",b" ")
    if not re.fullmatch(rb"unit[.]o:(?:[ \t]+[-+A-Za-z0-9_./]+)+[ \t]*\n",line):
        return None
    return tuple(line[7:-1].split())


def no_extra_inputs(raw,*,capable):
    # Any additional path is a veto, including a path that exists and still
    # hashes correctly. GNU as may omit higher-priority missing search paths.
    return capable is True and names(raw)==(b"unit.s",)


def snapshot(env,cxx,assembler,*,search=False):
    flags = ["-std=gnu++20","-O0","-g","-fPIC","-frandom-seed=regions","-Werror=date-time",
             "-fdiagnostics-color=never","-MD","-MF","unit.d","-MT","unit.o"]
    command(env,[cxx,*flags,"-S","unit.cpp","-o","unit.s"],"frontend")
    options = ["-I","fallback"] if search else []
    command(env,[assembler,*options,"-o","unit.o","unit.s"],"assembler")
    first = Path("unit.o").read_bytes()
    Path("assembler.d").unlink(missing_ok=True)
    command(env,[assembler,*options,"--MD","assembler.d","-o","unit.o","unit.s"],"assembler-deps")
    require(first==Path("unit.o").read_bytes(),"assembler-outputs")
    direct = Path("assembler.d").read_bytes()
    # The ordinary driver names its own temporary .s. It must never be
    # mistaken for evidence that some other file is safe to ignore.
    driver = ["-Wa,-I,fallback"] if search else []
    command(env,[cxx,*flags,*driver,"-c","unit.cpp","-o","unit.o"],"driver")
    expected = Path("unit.o").read_bytes()
    deps = Path("unit.d").read_bytes()
    Path("driver.d").unlink(missing_ok=True)
    command(env,[cxx,*flags,*driver,"-Wa,--MD,driver.d","-c","unit.cpp","-o","unit.o"],"driver-deps")
    require(expected==Path("unit.o").read_bytes() and deps==Path("unit.d").read_bytes(),"driver-outputs")
    return dict(assembly=Path("unit.s").read_bytes(),cpp=deps,object=expected,
                direct=direct,driver=Path("driver.d").read_bytes())


def listed(raw,suffix):
    return any(name==suffix or name.endswith(b"/"+suffix) for name in names(raw) or ())


def shape(raw):
    # Only classify names relative to this fixture. Never return raw text.
    parsed = names(raw)
    normalized = raw.replace(b"\\\n",b" ").split(b":",1)
    words = normalized[1].split() if len(normalized)==2 else []
    return dict(parsed=parsed is not None,expected_target=normalized[0].strip()==b"unit.o",
                lines=len(raw.splitlines()),entries=len(words),exact_input=words.count(b"unit.s"),
                asm=sum(p.endswith(b".s") for p in words),source=sum(p.endswith(b".cpp") for p in words),
                same_input=sum(p in (b"unit.s",b"./unit.s",os.getcwdb()+b"/unit.s") for p in words),
                unique=len(set(words)))


def run(cxx,*,describe=False):
    env = dict(PATH="/usr/bin:/bin",LC_ALL="C",SOURCE_DATE_EPOCH="1750000000",TMPDIR=str(Path.cwd()))
    arch = command(env,[cxx,"-print-prog-name=as"],"driver-query").decode().strip()
    assembler = shutil.which(arch,path=env["PATH"])
    require(assembler and b"GNU assembler" in command(env,[assembler,"--version"],"as-version"),
            "need-gnu-as")
    Path("fallback").mkdir()
    Path("fallback/shadow.inc").write_text(".byte 45\n")
    Path("nested.inc").write_text('.include "inner.inc"\n')
    path = Path("unit.cpp")
    base = 'extern "C" int demo(){ return 1; }\n'
    path.write_text(base)
    clean = snapshot(env,cxx,assembler)
    report = {"plain":names(clean["direct"])==(b"unit.s",)}
    if describe:
        report["plain_shape"] = {k:shape(clean[k]) for k in ("direct","driver")}
    examples = [
        ("blob",r'__asm__(".inc" "bin \"blob.bin\"");',"blob.bin",b"\x30",b"\x31"),
        ("include",r'__asm__(".incl" "ude \"local.inc\"");',"local.inc",b".byte 43\n",b".byte 44\n"),
        ("nested",r'__asm__(".incl" "ude \"nested.inc\"");',"inner.inc",b".byte 41\n",b".byte 42\n"),
        ("shadow",r'__asm__(".incl" "ude \"shadow.inc\"");',"shadow.inc",None,b".byte 46\n"),
    ]
    evidence = []
    for case,stmt,name,old,new in examples:
        path.write_text(base+stmt+"\n")
        require(b".incbin" not in path.read_bytes() and b".include " not in path.read_bytes(),"fixture")
        if old:
            Path(name).write_bytes(old)
        first = snapshot(env,cxx,assembler,search=case=="shadow")
        Path(name).write_bytes(new)
        second = snapshot(env,cxx,assembler,search=case=="shadow")
        require(first["cpp"]==second["cpp"] and first["assembly"]==second["assembly"]
                and first["object"]!=second["object"],"non-discriminating-"+case)
        suffix = name.encode()
        direct = all(listed(item["direct"],suffix) for item in (first,second))
        driver = all(listed(item["driver"],suffix) for item in (first,second))
        report[case] = {"as":direct,"driver":driver,"same_frontend":True,"object_changed":True}
        evidence += [first["direct"],second["direct"]]
    capable = report["plain"] and all(report[k]["as"] and report[k]["driver"] for k,*_ in examples)
    require(not any(no_extra_inputs(dep,capable=capable) for dep in evidence),"unsafe-policy")
    report["plain_screen"] = no_extra_inputs(clean["direct"],capable=capable)
    report["refused_external"] = len(evidence)
    return report


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--cxx",type=Path,required=True)
    cli.add_argument("--shape",action="store_true")
    cli.add_argument("--scratch",type=Path,required=True)
    args = cli.parse_args()
    os.umask(0o077)
    cxx = args.cxx.resolve(strict=True)
    with TemporaryDirectory(dir=args.scratch.resolve(strict=True),prefix="igcc-as-") as root,chdir(root):
        print(json.dumps(run(cxx,describe=args.shape),sort_keys=True))


if __name__=="__main__":
    try:
        main()
    except Failure as exc:
        print("Assembler probe refused",exc.args[0],file=sys.stderr)
        sys.exit(2)
    except Exception as exc:
        print("Assembler probe refused",type(exc).__name__,file=sys.stderr)
        sys.exit(2)
