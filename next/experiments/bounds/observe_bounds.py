# SPDX-License-Identifier: GPL-3.0-or-later
"""Inspect the two operands as well as the condition code. Research only."""
from collections import defaultdict
from pathlib import Path
import shutil
import sys

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent/k) for k in ("expression_sites","copied_body")]
import measure_sites as sites
import inline_body as inline
from find_sites import candidates,transform
from inline_body import SPLICE,change,edits,run,TOOL,digest,obs,require
from semantic import Snapshot,Job,single
from try_use import execute
from predict import predict
from tokens import changed_code,CODES


def source():
    text=inline.expanded().decode()
    p="tree inspect(tree *tp,int *walk,void *) {"
    text=change(text,p,(HERE/"trace.inc").read_text()+"\n"+p)
    p="    const unsigned decl=ref ? DECL_UID(ref) : 0;"
    text=change(text,p,p+"""
    if (!probe && !ref)
        record('C',uid,p,code,TREE_OPERAND(t,0),TREE_OPERAND(t,1));""")
    p="                ++x.emitted;"
    return change(text,p,p+"""
                if (!decl)
                    record('G',owner,p,c,a,assign?gimple_assign_rhs2(s):gimple_cond_rhs(s));""").encode()


def build(root,data):
    folder=root/"trace"
    folder.mkdir()
    shutil.copyfile(SPLICE/"pause.inc",folder/"pause.inc")
    shutil.copyfile(obs.CORE/"build",folder/"build")
    (folder/"delta.cc").write_bytes(data)
    binary=folder/"delta.so"
    proc=run(["bash",folder/"build",TOOL,binary],folder)
    require(not proc.returncode and binary.is_file(),proc.stderr[:1500])
    return binary


def traces(root):
    seen=defaultdict(lambda: defaultdict(list))
    path=root/"bounds"
    if path.is_file():
        for row in path.read_text().splitlines():
            phase,uid,line,column,code,left,right=row.split()
            require(phase in ("C","G") and code in CODES.values(),"record")
            seen[tuple(map(int,(uid,line,column)))][phase].append([code,left,right])
    return seen


def incompatible(start,late):
    # Changing only the predicate cannot generally recover another literal
    # or undo the loss of a branch. Treat all ordered constant bounds alike.
    if start[0] in ("eq_expr","ne_expr"):
        return False
    return any(":#" in v for v in (*start[1:],*late[1:]))


def condition(ledger,session,e):
    if e.kind!="compare":
        return dict(decline=False)
    item,=session.select([e])
    _,early,lower=item
    entry=ledger[early.key]
    c=single(entry["C"],"C++ node")
    g=single(entry["G"],"GIMPLE node")
    require(c[0]==early.code and g[0]==lower[2],"comparison log")
    return dict(early=c,late=g,inferred=changed_code(c[0],CODES[e.after],g[0]),
                decline=incompatible(c,g))


def micro():
    result={}
    for kind,typ in (("int","int"),("unsigned","unsigned long")):
        for op in ("<","<=",">",">=","==","!="):
            s=f"""{typ} number(int value) {{ return value + 1; }}

int main(int argc, char **)
{{
    if (number(argc) {op} 2)
        return 27;
    return 13;
}}

// Preserve an unchanged suffix. A final function has nothing to reuse.
int suffix() {{ return 0; }}
"""
            result[kind+":"+op]=s.encode()
    return result


def inputs():
    return dict(previous=inline.hashes(),test=sites.scripts(),plugin=digest(source()),
                programs={k:digest(v) for k,v in micro().items()},
                scripts={k:digest((HERE/k).read_bytes()) for k in ("observe_bounds.py","trace.inc","probe_bounds.py")})
