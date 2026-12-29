# SPDX-License-Identifier: GPL-3.0-or-later
"""Trace and separately check the integer bounds used in a candidate object."""
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"bounds"))
import observe_bounds as base
from observe_bounds import change,digest,require,sites,transform,condition,execute,TOOL
from predicate import plan


def source():
    s=base.source().decode()
    s=change(s,'#include "tree-pass.h"','#include "tree-pass.h"\n#include "fold-const.h"')
    p="tree inspect(tree *tp,int *walk,void *) {"
    s=change(s,p,(HERE/"adjust.inc").read_text()+"\n"+p)
    p="    if (!probe && !ref)\n        record('C'"
    s=change(s,p,"    if (!probe && !ref) keep_limit(code,TREE_OPERAND(t,0),TREE_OPERAND(t,1));\n"+p)
    s=change(s,"""            if (assign) gimple_assign_set_rhs_code(s,tree_code(e.new_code));
            else gimple_cond_set_code(as_a<gcond *>(s),tree_code(e.new_code));""",
             """            rewrite(s,owner,p,c,tree_code(e.new_code));""")
    return s.encode()


def inputs():
    return dict(prior=base.inputs(),plugin=digest(source()),
                scripts={k:digest((HERE/k).read_bytes()) for k in
                         ("adjust.inc","correct.py","run_normal.py","predicate.py")})


def micro():
    samples=base.micro()
    for name,text in list(samples.items()):
        if not name.startswith("int:"):
            continue
        # Keep the live value on the boundary while reversing its sign.
        samples["negative:"+name.split(":")[1]]=text.replace(b"value + 1",b"value - 3").replace(b" 2)",b" -2)")
    return samples


def sample(session,ledger,name,e,index,original,ref,simulate):
    j=session.job
    desc=condition(ledger,session,e)
    updated=transform(original,e)
    j.write(updated)
    direct=j.direct(TOOL).success()
    row=dict(line=e.line,column=e.column,kind=e.kind,index=index,changed=digest(updated),
             ordinary=direct.signatures(),condition=desc,reference_ns=direct.elapsed)
    if direct.diagnostics or direct.obj==ref.obj:
        row["status"]="ordinary declined"
        return row
    planned=None
    if desc["decline"]:
        try:
            planned=plan(desc["early"],desc["late"])
        except ValueError:
            row["status"]="unexplained"
            return row
    candidate,info=session.rebuild(updated)
    marker=session.root/"adjusted"
    if planned:
        code,value=planned
        require(marker.read_text()==f"{e.line} {e.column} {code} {value}\n","incorrect bound")
        row["repaired"]=list(planned)
        marker.unlink()
    else:
        require(not marker.exists(),"unplanned change")
    row.update(candidate=candidate.signatures(),ns=info["ns"],through=info["through"])
    same=candidate.signatures()==direct.signatures()
    row["status"]="same" if same else "different"
    if simulate:
        row["return_codes"]=[execute(j,p) for p in (ref,direct,candidate)]
        require(row["return_codes"][1]==row["return_codes"][2],"wrong answer")
    print(name,e.line,row["status"],row.get("repaired"),row.get("return_codes",""),flush=True)
    return row
