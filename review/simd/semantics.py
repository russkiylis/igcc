#!/usr/bin/env python3
"""Compare the native driver, preprocessor, diagnostics and target code. Never execute the emitted ISA."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "SOURCE_DATE_EPOCH": "1760000000",
       "CCACHE_DISABLE": "1", "IGCC_CACHE": "0", "IGCC_PIPE": "0", "IGCC_LD": "system"}
FLAGS = [[], ["-march=native"], ["-mno-avx"], ["-mno-sse2"], ["-mavx"], ["-mavx2"],
         ["-mavx2", "-mno-avx"], ["-m32"], ["-mx32"]]
ENDINGS = (b"", b"\n", b"\r", b"\r\n")


def digest(b):
    return sha256(b).hexdigest()


def inputs():
    for end in ENDINGS:
        for s in (b"", b"\xef\xbb\xbf", b"int a;", b"\\", b"?", b"??/", b"/**/??/", b"// end\\",
                  b"int \x00a;", b"//\xffq", b"int a = ;", b"/*", b'char a[] = "??/n";'):
            yield s+end
    for n in (0, 1, 14, 15, 16, 17, 30, 31, 32, 33, 62, 63, 64, 65, 4095, 4096, 8191):
        # Pack many alignments into one invocation. Keep diagnostic failures separate.
        for delimiter in (b"\n", b"\r", b"\r\n"):
            yield b" "*n+b"int id"+b"\\"+delimiter+b"ent = 1; /* ?\\? */"+delimiter
            yield b" "*n+b"int id"+b"??/"+delimiter+b"ent = 2;"+delimiter
            yield b"//"+b"\xf0\x9f\x98\x80"*(n//4)+b"\x00?\\"+delimiter+b"int swallowed;"+delimiter+b"int a;\n"
    yield b"".join(b" "*i+b"int x"+str(i).encode()+b"=3;\r\n" for i in range(128))


def execute(root, driver, env, args, output=None):
    if output:
        (root/output).unlink(missing_ok=True)
    p = sp.run([driver, "-frandom-seed=igcc", "-fdiagnostics-color=never", *args], cwd=root,
               env=env, timeout=30, capture_output=True)
    if p.returncode not in (0,1) or b"internal compiler error" in p.stderr:
        raise ValueError((driver, args, p.returncode, p.stderr[:150]))
    obj = (root/output).read_bytes() if output else b""
    if output and (p.returncode or not obj):
        raise ValueError("failed to build object")
    return p.returncode, p.stdout, p.stderr, obj


def run(root, directory):
    if platform.machine() != "x86_64":
        raise ValueError("expected x86-64")
    alt = ENV | ({"COMPILER_PATH":str(directory.resolve(strict=True))} if directory else {})
    record = dict(script=digest(Path(__file__).read_bytes()), arch="x86_64", languages={})
    for lang, ext, exe, standard, gcc, igcc in (("c", "c", "cc1", "-std=gnu17", "gcc", "igcc"),
                                             ("c++", "cc", "cc1plus", "-std=gnu++20", "g++", "ig++")):
        base = "/usr/bin/"+gcc
        test = base if directory else "/usr/bin/"+igcc
        binaries = []
        for cc, env in [(base, ENV), (test, alt)]:
            path = Path(sp.check_output([cc, "-print-prog-name="+exe], env=env, text=True).strip())
            if cc == test and env is alt and not path.samefile(
                    (directory or Path("/usr/libexec/igcc/14"))/exe):
                raise ValueError("unintended front end")
            binaries.append(digest(path.read_bytes()))
        if binaries[0]==binaries[1]:
            raise ValueError("stock compiler selected twice")
        name = "probe."+ext
        row = record["languages"][lang] = dict(stock=binaries[0], candidate=binaries[1], targets=[], scans=[])
        program = b"void f(unsigned *a,const unsigned *b) {for (int i=0;i<1024;++i)a[i]+=b[i];}\n"
        (root/name).write_bytes(program)
        for flags in FLAGS:
            key = [standard,*flags]
            macros, obj = [], []
            for cc, env in [(base, ENV), (test, alt)]:
                macros.append(execute(root, cc, env, [*key, "-dM", "-E", name]))
                obj.append(execute(root, cc, env, [*key, "-O3", "-c", name, "-o", "probe.o"], "probe.o"))
            if macros[0] != macros[1] or macros[0][0] or obj[0] != obj[1]:
                raise ValueError((lang, flags, "different target code, diagnostics or macros"))
            row["targets"].append(dict(flags=flags, macros=digest(macros[0][1]), object=digest(obj[0][3]),
                                       avx2=b"#define __AVX2__ 1\n" in macros[0][1]))
        corpus = list(inputs())
        for n, data in enumerate(corpus):
            (root/name).write_bytes(data)
            for flag in ["-E", "-fsyntax-only"]:
                opts = [standard, "-trigraphs", "-Wtrigraphs", flag, name]
                ref = execute(root, base, ENV, opts)
                result = execute(root, test, alt, opts)
                if result != ref:
                    raise ValueError((lang, n, flag, len(data), [i for i in range(4) if ref[i]!=result[i]],
                                      ref[2][:130], result[2][:130]))
                row["scans"].append([n,flag,digest(data),ref[0],digest(ref[1]),digest(ref[2])])
        print(lang, len(corpus), "inputs,",len(row["scans"]), "comparisons,",len(FLAGS), "targets", flush=True)
    return record


def check(doc):
    if (doc["script"]!=digest(Path(__file__).read_bytes()) or doc["arch"]!="x86_64"
            or set(doc["languages"])!={"c","c++"}):
        raise ValueError("unexpected provenance")
    for lang, row in doc["languages"].items():
        targets = row["targets"]
        if (row["candidate"]==row["stock"] or [t["flags"] for t in targets] != FLAGS
                or [t["avx2"] for i,t in enumerate(targets) if i!=1] != [False]*4+[True]+[False]*3):
            raise ValueError("target settings")
        expected = [(n,f,digest(b)) for n,b in enumerate(inputs()) for f in ("-E","-fsyntax-only")]
        for entry, ref in zip(row["scans"], expected, strict=True):
            if tuple(entry[:3])!=ref or entry[3] not in (0,1) or len(entry)!=6:
                raise ValueError("input or status")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    p.add_argument("--candidate",type=Path,help="directory with cc1 and cc1plus, default installed igcc")
    p.add_argument("--check",action="store_true")
    args=p.parse_args()
    if args.check:
        check(json.loads(args.out.read_text()))
    else:
        with tempfile.TemporaryDirectory(prefix="igcc-cross-") as tmp:
            data=run(Path(tmp),args.candidate)
        check(data)
        args.out.write_text(json.dumps(data,separators=(",",":"))+"\n")
