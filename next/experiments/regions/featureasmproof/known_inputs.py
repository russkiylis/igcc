#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Can a private GNU as invocation prove which two files it was asked to read?"""
from argparse import ArgumentParser
from contextlib import chdir
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import stat
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"featureasm"))
import probe_as as a
from probe_as import command,names,require

PRIMARY = Path("unit.cpp")
ASSEMBLY = Path("unit.s")
OBJECT = Path("unit.o")
FLAGS = ["-std=gnu++20","-O0","-g","-fPIC","-frandom-seed=regions","-Werror=date-time",
         "-fdiagnostics-color=never","-MD","-MF","unit.d","-MT","unit.o"]


def regular(path):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and
            path.absolute()==path.resolve(strict=True) and before.st_size<=64<<20,"ambiguous-input")
    data = path.read_bytes()
    after = path.lstat()
    def identity(st):
        return (st.st_dev,st.st_ino,st.st_mode,st.st_uid,st.st_gid,st.st_nlink,st.st_size,
                st.st_mtime_ns,st.st_ctime_ns)
    require(identity(before)==identity(after) and len(data)==before.st_size,"changed-input")
    return data


def known(dep,frontend,expected_asm,*,verified):
    """Permit exactly one bound assembly path and the already checked primary source."""
    direct = names(dep)
    control = names(frontend)
    # DWARF can expand the front end's relative source into the same
    # literal absolute path. Only these two known spellings are admissible.
    primary = {bytes(PRIMARY),bytes(PRIMARY.absolute())}
    if verified is not True or not direct or not control or len(direct)!=2:
        return False
    if control[0] not in primary or sum(v in primary for v in control)!=1 or expected_asm in primary:
        return False
    return direct.count(expected_asm)==1 and sum(v in primary for v in direct)==1


def observe_driver(real_as,argv):
    # Invoked by the compiler instead of as only for the private proof.
    # Fail closed on extra flags or operands. Record once, then exec the
    # same assembler with the original arguments unchanged.
    require(len(argv)>=5 and argv[-5:-1]==["--MD","captured.d","-o","unit.o"]
            and tuple(argv[:-5]) in ((),("--64",),("--noexecstack",),("--64","--noexecstack"),
                                      ("--gdwarf-5","--64")),"unexpected-as-argv")
    src = Path(argv[-1])
    require(src.is_absolute() and src.parent==Path(os.environ["TMPDIR"])
            and str(src)==argv[-1] and src.suffix==".s","unexpected-as-input")
    raw = regular(src)
    with Path("capture.json").open("x") as stream:
        json.dump([str(src),sha256(raw).hexdigest()],stream)
    os.execv(real_as,[real_as,*argv])


def shape(argv):
    """Only report known options and path-independent shape bits."""
    tags = {"--64":"64","--noexecstack":"noexec","--MD":"MD","captured.d":"dep",
            "-o":"o","unit.o":"obj","--gdwarf-5":"d5","--gdwarf-4":"d4",
            "--gdwarf-3":"d3","--gdwarf-2":"d2","--debug-prefix-map":"map",
            "-v":"v","-g":"g","-I":"I","--generate-missing-build-notes":"notes"}
    def tag(arg):
        if arg in tags:
            return tags[arg]
        if arg.startswith("-"):
            return "option"
        if arg.endswith(".s"):
            return "abs_s" if arg.startswith("/") else "rel_s"
        return "operand"
    return [tag(arg) for arg in argv[:20]]


def proof(cxx,*,describe=False):
    root = Path.cwd()
    tmp = root/"temporary"
    tmp.mkdir(mode=0o700)
    env = dict(PATH="/usr/bin:/bin",LC_ALL="C",SOURCE_DATE_EPOCH="1750000000",TMPDIR=str(tmp))
    path = command(env,[cxx,"-print-prog-name=as"],"driver-query").decode().strip()
    assembler = shutil.which(path,path=env["PATH"])
    require(assembler is not None,"missing-assembler")
    binary = Path(assembler).resolve(strict=True)
    initial_as = sha256(binary.read_bytes()).digest()

    # The capability run checks both driver and direct invocation for all
    # four changed inputs. Its own original one-path policy is unchanged.
    with TemporaryDirectory(dir=root) as temp,chdir(temp):
        evidence = a.run(cxx)
    capable = all(all(evidence[case].values()) for case in ("blob","include","nested","shadow"))
    plain = b'extern "C" int demo(){ return 1; }\n'
    PRIMARY.write_bytes(plain)
    command(env,[cxx,*FLAGS,"-S",PRIMARY,"-o",ASSEMBLY],"frontend")
    original = regular(ASSEMBLY)
    direct_frontend = regular(Path("unit.d"))
    command(env,[binary,"-o",OBJECT,ASSEMBLY],"ordinary-as")
    control = regular(OBJECT)
    command(env,[binary,"--MD","explicit.d","-o",OBJECT,ASSEMBLY],"explicit-as")
    require(regular(OBJECT)==control and regular(PRIMARY)==plain and regular(ASSEMBLY)==original,
            "direct-disagreement")
    direct = known(regular(Path("explicit.d")),direct_frontend,bytes(ASSEMBLY),verified=capable)

    command(env,[cxx,*FLAGS,"-c",PRIMARY,"-o",OBJECT],"ordinary-driver")
    obj = regular(OBJECT)
    cpp = regular(Path("unit.d"))
    command(env,[cxx,*FLAGS,"-Wa,--MD,ordinary.d","-c",PRIMARY,"-o",OBJECT],"driver-observation")
    require(regular(OBJECT)==obj and regular(Path("unit.d"))==cpp,"ordinary-driver-disagreement")
    # The temporary filename in an ordinary --MD result has no independent
    # witness, so the ordinary path must still decline it.
    unbound = known(regular(Path("ordinary.d")),cpp,bytes(ASSEMBLY),verified=capable)
    require(not unbound and not any(tmp.iterdir()),"unknown-driver-input")

    tools = root/"tools"
    tools.mkdir(mode=0o700)
    adapter = tools/"as"
    helper = str(Path(__file__).resolve())
    adapter.write_text("#!/usr/bin/python3 -B\nimport runpy,sys,json\n"
                       "with open('entered','x') as fp: fp.write('ok')\n"
                       f"module=runpy.run_path({helper!r})\n"
                       "with open('shape.json','x') as fp: json.dump(module['shape'](sys.argv[1:]),fp)\n"
                       "try:\n"
                       f"    module['observe_driver']({str(binary)!r},sys.argv[1:])\n"
                       "except module['a'].Failure as exc:\n"
                       "    with open('refusal','x') as fp: fp.write(exc.args[0])\n"
                       "    raise\n")
    adapter.chmod(0o700)
    # This optional, local -B probe must agree with the unmodified driver.
    # An unsupported argument layout is a refusal, never an authorization.
    captured = observed = identical = False
    try:
        command(env,[cxx,"-B"+str(tools)+"/",*FLAGS,"-Wa,--MD,captured.d","-c",
                     PRIMARY,"-o",OBJECT],"adapter")
        target,signature = json.loads(regular(Path("capture.json")))
        observed = True
        identical = signature==sha256(original).hexdigest()
        require(regular(OBJECT)==obj and regular(Path("unit.d"))==cpp,"captured-disagreement")
        captured = known(regular(Path("captured.d")),cpp,os.fsencode(target),
                         verified=capable and identical)
    except a.Failure as exc:
        if exc.args!=("adapter",):
            raise
    require(regular(PRIMARY)==plain and regular(ASSEMBLY)==original and
            initial_as==sha256(binary.read_bytes()).digest(),"input-drift")
    report = dict(external_observed=capable,explicit_input_screen=direct,
                ordinary_driver_screen=unbound,observed_argv=observed,
                same_assembly=identical,captured_driver_screen=captured)
    if describe:
        refusal = Path("refusal").read_text() if Path("refusal").exists() else "none"
        require(refusal in ("none","unexpected-as-argv","unexpected-as-input","ambiguous-input",
                            "changed-input"),"bad-stage")
        report.update(entered=Path("entered").exists(),witness=Path("capture.json").exists(),
                      shape=json.loads(regular(Path("shape.json"))) if Path("shape.json").exists() else [],
                      refusal=refusal)
    return report


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--cxx",type=Path,required=True)
    cli.add_argument("--scratch",type=Path,required=True)
    cli.add_argument("--describe",action="store_true")
    args = cli.parse_args()
    try:
        os.umask(0o077)
        tool = args.cxx.resolve(strict=True)
        with TemporaryDirectory(dir=args.scratch.resolve(strict=True),prefix="igcc-proof-") as temp,chdir(temp):
            print(json.dumps(proof(tool,describe=args.describe),sort_keys=True))
    except a.Failure as exc:
        print("Assembler proof refused",exc.args[0],file=sys.stderr)
        sys.exit(2)
    except Exception as exc:
        print("Assembler proof refused",type(exc).__name__,file=sys.stderr)
        sys.exit(2)
