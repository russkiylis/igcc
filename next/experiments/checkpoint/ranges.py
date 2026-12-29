# SPDX-License-Identifier: GPL-3.0-or-later
"""Use an earlier source line map only to postpone the first skipped frame."""
import shutil
import sys

from compose import ORIGINAL
sys.path.insert(0,str(ORIGINAL))
from rebuild import LIMIT,POISON,digest,one_body,require


def spans(rows,n,lines):
    result=[]
    last=0
    for line in rows:
        label,index,start,end=line.split()
        i,a,b=map(int,(index,start,end))
        require(label=="span" and last<i<=n and 1<=a<=b<=lines,"invalid extent")
        result.append((i,a,b))
        last=i
    require(bool(result),"no main source ranges")
    return result


def predict(known,before,after):
    # Only the fixed line-preserving changes in the benchmark are supported.
    a,b=before.splitlines(keepends=True),after.splitlines(keepends=True)
    require(len(a)==len(b),"line count changed")
    lines=[i for i,(x,y) in enumerate(zip(a,b,strict=True),1) if x!=y]
    require(0<len(lines)<=32,"unexpected edit")
    matches={line:[i for i,x,y in known if x<=line<=y] for line in lines}
    require(all(matches.values()),("unmapped edits",lines))
    return max(max(row) for row in matches.values()),matches


def regions(before,scratch,changed,first_skip,n):
    require(1<=first_skip<=n and 1<=len(changed)<=32 and POISON not in before
            and scratch.count(POISON)==1 and POISON in scratch[changed[-1][4]:],"invalid partial output")
    last=left=right=0
    details=[]
    for i,a,b,c,d in changed:
        require(last<i<first_skip and left<=a<b<=len(before)
                and right<=c<d<=len(scratch)-len(POISON),"invalid edit ordering")
        require(before[left:a]==scratch[right:c],"untracked assembly before edit")
        old=one_body(before[a:b])
        new=one_body(scratch[c:d])
        require(old[:2]==new[:2] and old[3]==new[3] and old[2]!=new[2],
                "different symbol, directive or unchanged function")
        details.append(dict(index=i,symbol=digest(old[0]),old=digest(old[2]),new=digest(new[2]),
                            size_old=len(old[2]),size_new=len(new[2]),start=a,end=b,trial_start=c,trial_end=d))
        last,left,right=i,b,d
    return details


def join(saved,partial,dest,events,first_skip,n):
    require(0<saved.stat().st_size<LIMIT and 0<partial.stat().st_size<LIMIT,"oversized assembly")
    end_old,end_new=events[-1][2],events[-1][4]
    require(0<end_old<saved.stat().st_size and 0<end_new<partial.stat().st_size,"join position")
    with saved.open("rb") as base, partial.open("rb") as trial:
        prefix=base.read(end_old)
        part=trial.read()
        details=regions(prefix,part,events,first_skip,n)
        with dest.open("xb") as out:
            out.write(part[:end_new])
            shutil.copyfileobj(base,out,1<<20)
    require(dest.stat().st_size==saved.stat().st_size+end_new-end_old,"joined length")
    return details
