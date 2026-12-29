# SPDX-License-Identifier: GPL-3.0-or-later
"""Determine available edits before changing anything. One alternative per source position."""
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"concurrent"))
from predict import predict
from semantic import require
from tokens import CMP,RET,compare,CODES

CHANGE={b"<":b"<=",b"<=":b"<",b">":b">=",b">=":b">",b"==":b"!=",b"!=":b"=="}


def scan(data,facts):
    changes=[]
    for i,line in enumerate(data.split(b"\n"),1):
        choices=[]
        if match:=RET.fullmatch(line):
            key=i,match.start(2)+1
            origins=facts.get(key,())
            owners={n.key[0] for n in origins}
            names={t.word.encode() for row in facts.values() for t in row if
                   t.code=="return_expr" and t.decl and t.key[0] in owners}
            choices=[match[1]+v+match[3] for v in sorted(names-{match[2]})]
        elif len(matches:=list(CMP.finditer(line)))==1:
            op=matches[0]
            choices=[line[:op.start()]+CHANGE[op[1]]+line[op.end():]]
        for alternative in choices[:1]:
            try:
                e=compare(i,line,alternative)
            except ValueError:
                continue
            changes.append(e)
    return changes


def transform(data,change):
    lines=data.split(b"\n")
    n,c=change.line-1,change.column-1
    line=lines[n]
    end=c+len(change.before)
    require(line[c:end]==change.before,"source selection mismatch")
    lines[n]=line[:c]+change.after+line[end:]
    return b"\n".join(lines)


def candidates(session):
    found=scan(session.original,session.before)
    typed=0
    matches=[]
    for e in found:
        a=session.before.get((e.line,e.column),())
        if len(a)!=1 or a[0].code!=CODES.get(e.before,"return_expr"):
            continue
        typed+=1
        try:
            _,rows=predict(session,session.select([e]))
        except ValueError:
            continue
        matches.append((e,rows[0][3]))
    return len(found),typed,matches
