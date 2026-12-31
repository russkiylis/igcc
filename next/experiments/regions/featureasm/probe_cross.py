#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare an actual traced GCC frontend with separate x86-64 object production on macOS."""
from argparse import ArgumentParser
from contextlib import chdir
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"featurepaths"))
from probe_names import compile_unit,direct,shared,need,FLAGS


def experiment(tool):
    root = Path.cwd()
    src = root/"unit.cpp"
    header = root/"private.h"
    inc = root/"inc"
    inc.mkdir()
    header.write_bytes(b"#define QT_FEATURE_sample 1\n")
    src.write_bytes(b'#include "private.h"\n__asm__(".inc" "bin \\"payload.bin\\"");\n')
    proof = []
    for payload in (b"first example",b"other example"):
        Path("payload.bin").write_bytes(payload)
        names,dep,assembly = compile_unit(tool,src,inc,False)
        state = direct.inspect(names,dep,header)
        # Cross cc1plus produces GNU-style debug assembly. Generate the ELF
        # independently from the same tiny C++ input with Clang's assembler.
        command = ["/usr/bin/clang++","-target","x86_64-linux-gnu","-nostdinc",*FLAGS,
                   "-isystem"+str(inc),"-c",src,"-o","clang.o"]
        result = subprocess.run(command,capture_output=True,timeout=30,
                                env=dict(PATH="/usr/bin:/bin",LC_ALL="C",TMPDIR=str(root)))
        need(not result.returncode and not result.stderr,"clang failed")
        obj = Path("clang.o").read_bytes()
        need(b".incbin" in assembly and payload in obj and b"payload.bin" not in dep,"bad fixture")
        proof.append((names,dep,assembly,state,obj))
    old,new = proof
    checked = shared._Batch(header,None).inspect(shared.Request(old[0],old[1]))
    need(old[:4]==new[:4] and old[3]==checked and old[4]!=new[4],"insufficient witness")
    return dict(frontend_same=True,depfile_same=True,old_stamp_accepted=True,clang_elf_changed=True)


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--frontend",required=True,type=Path)
    cli.add_argument("--scratch",required=True,type=Path)
    args = cli.parse_args()
    try:
        os.umask(0o077)
        binary = args.frontend.resolve(strict=True)
        with TemporaryDirectory(dir=args.scratch.resolve(strict=True),prefix="igcc-input-") as tmp,chdir(tmp):
            print(json.dumps(experiment(binary),sort_keys=True))
    except Exception as exc:
        print("Cross probe refused",type(exc).__name__,file=sys.stderr)
        sys.exit(2)
