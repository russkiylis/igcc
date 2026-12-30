#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Negative controls for feature-use heuristics with independent cc1plus binaries."""
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import sys
from measure import HERE, pair, invoke, DEF, digest, need, direct

KEY = b"QT_FEATURE_example"
HEADER = Path("config.h")
SOURCE = Path("unit.cc")
CASES = {
    "unused": "int result = 4;",
    "pasted": "#define ENABLED(k) QT_FEATURE_##k\nint result = ENABLED(example);",
    "condition": "#if QT_FEATURE_example > 0\nint yes;\n#else\nint no;\n#endif",
    "defined": "#ifdef QT_FEATURE_example\nint yes;\n#endif",
    "debug": "int result = 4;",
    "redefined": "#define QT_FEATURE_example 1\nint result = 4;",
    "optional": '#if __has_include("optional.h")\nint result = QT_FEATURE_example;\n#else\nint result;\n#endif',
}


def run(ref, traced):
    results = {}
    for case, body in CASES.items():
        with TemporaryDirectory(dir=HERE) as tmp, chdir(tmp):
            tool = SimpleNamespace(ref=ref, trial=traced,
                env=dict(PATH="/usr/bin:/bin",LC_ALL="C",SOURCE_DATE_EPOCH="1750000000"),
                flags=["-std=gnu++20","-g3" if case=="debug" else "-g","-O0","-quiet","-nostdinc",
                       "-Werror","-frandom-seed=features","-fdiagnostics-color=never"])
            SOURCE.write_text('#include "config.h"\n'+body+'\n')
            HEADER.write_bytes(b"#define "+KEY+b" 1\n")
            old=pair(tool,SOURCE)
            need(not old[0] and not old[1],"bad baseline")
            names=direct.queries(old[5])
            stamp=direct.inspect(names,old[3],HEADER)[1]
            maps={}
            for opt in ("-dU","-dD","-dM"):
                status,err,out,dep=invoke(tool,ref,SOURCE,opt)
                need(not status and not err and dep==old[3],"preprocessor status")
                maps[opt]=DEF.findall(out).count(KEY)
            HEADER.write_bytes(b"#define "+KEY+b" -1\n")
            if case=="optional":
                Path("optional.h").write_text("// now present\n")
            changed=direct.inspect(names,old[3],HEADER)[1]!=stamp
            new=pair(tool,SOURCE)
            # Remove only the size of the edited header, which necessarily grows by one.
            st=HEADER.stat()
            prefix=b"f %d %d "%(st.st_dev,st.st_ino)
            def normalize(trace):
                return [prefix if x.startswith(prefix) else x for x in trace.splitlines()]
            results[case]=dict(observed=maps["-dU"], definitions=maps["-dD"], final=maps["-dM"],
                search_changed=changed,status=new[0],diagnostics=bool(new[1]),assembly_equal=new[2]==old[2],
                dependencies_equal=new[3]==old[3],regions_equal=normalize(new[4])==normalize(old[4]),
                equivalent=old[:4]==new[:4])
            print(case,results[case],flush=True)
    return results


if __name__=="__main__":
    ref,trial,out=map(Path,sys.argv[1:])
    report=dict(format=1,script=digest(Path(__file__).read_bytes()),cases=run(ref.resolve(),trial.resolve()))
    with out.open("x") as f:
        json.dump(report,f,sort_keys=True,indent=2)
        f.write("\n")
