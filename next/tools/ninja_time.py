#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure one Ninja invocation from output intervals. No build commands are executed."""
from argparse import ArgumentParser
from collections import Counter,defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from stat import S_ISREG
import sys

KINDS=("object","archive","link","other")
LABELS={"en":("Objects","Static libraries","Named programs","Other outputs"),
        "ru":("Объекты","Статические библиотеки","Указанные программы","Прочие выходы")}
LIMIT=256<<20
HEADER=re.compile(rb"# ninja log v[567]\r?\n")
HASH=re.compile(rb"[0-9a-fA-F]{1,16}")


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def snapshot(path,limit=LIMIT):
    s=path.lstat()
    need(S_ISREG(s.st_mode) and s.st_size<=limit,"expected an ordinary file within the size limit")
    with path.open("rb") as f:
        identity=lambda x:(x.st_dev,x.st_ino,x.st_size,x.st_mtime_ns,x.st_ctime_ns)
        data=f.read(s.st_size+1)
        need(len(data)==s.st_size and identity(s)==identity(os.fstat(f.fileno()))==identity(path.lstat()),
             "file changed during inspection")
        return data


def directory(folder):
    folder=folder.resolve(strict=True)
    need(folder.is_dir() and (folder/"build.ninja").is_file(),"expected a configured Ninja directory")
    f=folder/".ninja_log"
    data=snapshot(f) if f.is_symlink() or f.exists() else b""
    need(not data or HEADER.match(data) and data.endswith(b"\n"),"incomplete or unknown Ninja log")
    s=folder.stat()
    path=sha256(os.fsencode(folder)+f":{s.st_dev}:{s.st_ino}".encode()).hexdigest()
    return path,data


def mark(folder,output):
    path,data=directory(folder)
    record=dict(format=1,folder=path,length=len(data),prefix=sha256(data).hexdigest())
    with open(output,"x",opener=lambda name,flags:os.open(name,flags,0o600)) as file:
        file.write(json.dumps(record,sort_keys=True)+"\n")


def tail(folder,token):
    path,data=directory(folder)
    old=json.loads(snapshot(token,4096))
    need(isinstance(old,dict) and old.get("format")==1 and old.get("folder")==path,
         "mark belongs to another build directory")
    n=old.get("length")
    need(type(n) is int and 0<=n<=len(data) and (n==0 or data[n-1:n]==b"\n") and
         sha256(data[:n]).hexdigest()==old.get("prefix"),
         "Ninja log was compacted, truncated or replaced. Mark again before the next build")
    return data[n:],n==0


def edges(data,header=True,programs=()):
    if header and data:
        h=HEADER.match(data)
        need(h,"expected Ninja log v5, v6 or v7")
        data=data[h.end():]
    need(not data or data.endswith(b"\n"),"incomplete log")
    programs={os.fsencode(name) for name in programs}
    seen=set()
    groups=defaultdict(set)
    previous=0
    for line in data.splitlines():
        fields=line.split(b"\t")
        need(len(fields)==5,"malformed log entry")
        a,b,stamp,name,digest=fields
        need(name and a.isdigit() and b.isdigit() and re.fullmatch(rb"-?[0-9]+",stamp)
             and HASH.fullmatch(digest),"malformed Ninja fields")
        a,b=int(a),int(b)
        need(0<=a<=b<1<<63 and previous<=b and name not in seen,
             "overlapping invocations, duplicate output or unordered timestamps")
        previous=b
        seen.add(name)
        kind=("link" if name in programs else "archive" if name.endswith(b".a") else
              "object" if name.endswith((b".o",b".obj")) else "other")
        groups[a,b,digest].add(kind)
    # Names, mtimes and command hashes never enter a report.
    result=[]
    for (a,b,_),kinds in groups.items():
        specific=kinds-{"other"}
        need(len(specific)<=1,"ambiguous output classes for one command")
        result.append((a,b,next(iter(specific),"other")))
    return result


def measure(rows):
    events=defaultdict(list)
    table={k:dict(count=0,sum_ms=0,active_ms=0,alone_ms=0) for k in KINDS}
    for a,b,kind in rows:
        need(type(a) is int and type(b) is int and 0<=a<=b and kind in table,"invalid interval")
        table[kind]["count"]+=1
        table[kind]["sum_ms"]+=b-a
        events[a].append((kind,1))
        events[b].append((kind,-1))
    previous=peak=overlap=idle=0
    active=Counter()
    for t in sorted(events):
        dt=t-previous
        running=[k for k,n in active.items() if n]
        for k in running:
            table[k]["active_ms"]+=dt
        if not running:
            idle+=dt
        elif len(running)==1:
            table[running[0]]["alone_ms"]+=dt
        else:
            overlap+=dt
        for kind,delta in events[t]:
            active[kind]+=delta
        peak=max(peak,sum(active.values()))
        previous=t
    need(not any(active.values()) and
         sum(row["alone_ms"] for row in table.values())+overlap+idle==previous,"bad accounting")
    return dict(format=1,window_ms=previous,idle_ms=idle,mixed_ms=overlap,peak=peak,kinds=table)


def show(d,lang):
    ru=lang=="ru"
    if not d["window_ms"]:
        return "Нет измеримых интервалов Ninja" if ru else "No measurable Ninja intervals"
    title=("Категория","Задачи","Сумма","Активно","Отдельно") if ru else (
        "Category","Jobs","Sum","Active","Alone")
    fmt="{:<25} {:>8} {:>11} {:>11} {:>11}"
    out=[fmt.format(*title)]
    for name,k in zip(LABELS[lang],KINDS):
        row=d["kinds"][k]
        out.append(fmt.format(name,row["count"],*(f"{row[v]/1000:.3f}" for v in
                        ("sum_ms","active_ms","alone_ms"))))
    labels=("Секунды","До последней задачи","Разные категории вместе","Паузы","Пик задач") if ru else (
        "Seconds","Through last job","Different categories together","Gaps","Peak jobs")
    out.append(f'{labels[0]} · {labels[1]} {d["window_ms"]/1000:.3f} · '
               f'{labels[2]} {d["mixed_ms"]/1000:.3f} · {labels[3]} {d["idle_ms"]/1000:.3f}')
    out.append(f'{labels[4]} {d["peak"]}')
    return "\n".join(out)


def main():
    p=ArgumentParser(description=__doc__)
    actions=p.add_subparsers(dest="action",required=True)
    for name,help_text in (("mark","save a local marker before one invocation"),
                           ("read","measure entries after the marker"),
                           ("single","read a log known to contain one invocation only")):
        cmd=actions.add_parser(name,help=help_text)
        if name=="single":
            cmd.add_argument("log",type=Path)
        else:
            cmd.add_argument("build",type=Path)
            cmd.add_argument("marker",type=Path)
        if name!="mark":
            cmd.add_argument("--program",action="append",default=[],help="exact path as written in .ninja_log")
            cmd.add_argument("--json",action="store_true")
            cmd.add_argument("--lang",choices=tuple(LABELS),default="en")
    args=p.parse_args()
    if args.action=="mark":
        return mark(args.build,args.marker)
    data,header=(snapshot(args.log),True) if args.action=="single" else tail(args.build,args.marker)
    d=measure(edges(data,header,args.program))
    print(json.dumps(d,sort_keys=True,indent=2) if args.json else show(d,args.lang))


if __name__=="__main__":
    try:
        main()
    except (ValueError,OSError) as e:
        reason=e.strerror if isinstance(e,OSError) else str(e)
        sys.exit("ninja_time: "+str(reason))
