# SPDX-License-Identifier: GPL-3.0-or-later
"""Small, closed input language for the benchmark. A match does not prove equivalence."""
from dataclasses import dataclass
import re

CMP=re.compile(rb'(?<![<>=!+*/&|^-])(<=|>=|==|!=|<|>)(?![<>=!])')
RET=re.compile(rb'([ ]*return +(?:[A-Za-z_][A-Za-z0-9_]*::)+)([A-Za-z_][A-Za-z0-9_]*)(; *)')
BAD=re.compile(rb'[^ -~]|[/#\\?"\x27]')
FAMILIES=({b"<",b"<=",b">=",b">"},{b"==",b"!="})
CODES={b"<":"lt_expr",b"<=":"le_expr",b">":"gt_expr",b">=":"ge_expr",
       b"==":"eq_expr",b"!=":"ne_expr"}


@dataclass(frozen=True)
class Edit:
    line: int
    kind: str
    column: int
    before: bytes
    after: bytes


def compare(line,old,new):
    if BAD.search(old) or BAD.search(new) or max(len(old),len(new))>512:
        raise ValueError("unsupported source bytes")
    a,b=RET.fullmatch(old),RET.fullmatch(new)
    if a and b and a[1]==b[1] and a[2]!=b[2] and a[3]==b[3]:
        return Edit(line,"member",a.start(2)+1,a[2],b[2])
    lhs,rhs=list(CMP.finditer(old)),list(CMP.finditer(new))
    if len(lhs)==len(rhs)==1:
        a,b=lhs[0],rhs[0]
        if (a[1]!=b[1] and old[:a.start()]==new[:b.start()] and old[a.end():]==new[b.end():]
            and old[:a.start()].endswith(b" ") and old[a.end():].startswith(b" ")
            and any(a[1] in group and b[1] in group for group in FAMILIES)):
            return Edit(line,"compare",a.start()+1,a[1],b[1])
    raise ValueError("unsupported expression")


def edits(original,updated):
    for data in (original,updated):
        if len(data)>1024*1024 or b"\r" in data or b"\0" in data:
            raise ValueError("unsupported file")
    changes=[compare(i,a,b) for i,(a,b) in enumerate(zip(original.split(b"\n"),updated.split(b"\n"),
                                                        strict=True),1) if a!=b]
    if not 1<=len(changes)<=16:
        raise ValueError("expected one to sixteen edits")
    return changes


def changed_code(old,new,lowered):
    """Find the unique integral predicate after operand and branch reversal."""
    reverse={"lt_expr":"gt_expr","gt_expr":"lt_expr","le_expr":"ge_expr","ge_expr":"le_expr",
             "eq_expr":"eq_expr","ne_expr":"ne_expr"}
    invert={"lt_expr":"ge_expr","gt_expr":"le_expr","le_expr":"gt_expr","ge_expr":"lt_expr",
            "eq_expr":"ne_expr","ne_expr":"eq_expr"}
    pairs={(old,new)}
    for table in (reverse,invert):
        pairs.update({(table[a],table[b]) for a,b in pairs})
    allowed={b for a,b in pairs if a==lowered}
    if len(allowed)!=1 or lowered in allowed:
        raise ValueError("no unique predicate")
    return allowed.pop()
