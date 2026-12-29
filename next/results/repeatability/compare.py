#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pair the same edit in the same block of lab4 trials, including the very first edit."""
from argparse import ArgumentParser
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
REPORTS=HERE.parents[1]/"debug/results"
PROJECTS={
    "sdktool-debug-balanced":("sdktool `-O0 -g`",4,12),
    "controls-debug-balanced":("Qt Quick `-O0 -g`",4,8),
    "sdktool-lean-balanced":("sdktool `-O0 -g0`",4,12),
    "controls-lean-quick":("Qt Quick `-O0 -g0`",3,8),
    "tasks":("QtConcurrent `-Og -g`",3,6),
}


def require(ok,why):
    if not ok:
        raise ValueError(why)


def paired(d,n,edits):
    rows=d["runs"]
    require(len(rows)==n*n,"missing blocks")
    sides={"plain","default","live"}
    if n==4:
        sides.add("lab3")
    for slot in range(n):
        require({row["side"] for row in rows[slot::n]}==sides,"unbalanced position")
    blocks=[]
    for i in range(0,len(rows),n):
        block={}
        for row in rows[i:i+n]:
            times=[s["ns"] for s in row["steps"]]
            require(len(times)==1+edits and all(type(t) is int and t>0 for t in times),"step times")
            block[row["side"]]=times
        require(set(block)==sides,"comparison group")
        blocks.append(block)
    return blocks


def summarize():
    info=json.loads((REPORTS/"identity.json").read_text())
    records={}
    sequences={}
    for name,(title,count,edits) in PROJECTS.items():
        data=gzip.decompress((REPORTS/(name+".json.gz")).read_bytes())
        require(sha256(data).hexdigest()==info["reports"][name],"changed archive")
        doc=json.loads(data)
        blocks=paired(doc,count,edits)
        source=[e.get("source",e.get("sha")) for e in doc["edits"]]
        require(len(set(source))==len(source)==edits and all(source) and
                sequences.setdefault(name.split("-")[0],source)==source,"different edit series")
        stats={}
        for side in ("plain","default"):
            pairs=[(b[side],b["live"]) for b in blocks]
            cold=[ref[0]/lab[0] for ref,lab in pairs]
            series=[sum(ref[1:])/sum(lab[1:]) for ref,lab in pairs]
            slower=Counter(i for ref,lab in pairs for i in range(1,edits+1) if lab[i]>=ref[i])
            stats[side]=dict(clean=cold,series=series,count=count*edits,
                             wins=count*edits-sum(slower.values()),slower=slower)
        records[name]=stats
    require(len({h for changes in sequences.values() for h in changes})==26,"distinct edits")
    return records


def page(records,ru):
    def say(a,b):
        return b if ru else a

    def span(values):
        s=f"{min(values):.3f}–{max(values):.3f}×"
        return s.replace(".",",") if ru else s

    totals={k:sum(row[k]["wins"] for row in records.values()) for k in ("plain","default")}
    count=sum(row["plain"]["count"] for row in records.values())
    require((totals["plain"],totals["default"],count)==(170,159,170),"recount")
    require(all(set(row["default"]["slower"])<={1} for row in records.values()),"different slow edits")
    result=[say("# How repeatable were the lab4 results?","## По-русски"),""]
    result.append(say(
        "**lab4 beat GCC 16.2 in 170 of 170 paired edits and ig++ exp2 in 159 of 170.** "
        "All eleven losses to exp2 were on the first edit in a session. [По-русски](#по-русски)",
        "**В 170 из 170 пар правки с lab4 были быстрее, чем с GCC 16.2. В 159 из 170 пар выиграли у ig++ exp2.** "
        "Все 11 проигрышей обычному ig++ пришлись на первую правку в сеансе."))
    result.extend(["",say(
        "These are repetitions of 26 different edits across three workloads on one Ryzen 5 3600. "
        "The two sdktool and two Qt Quick rows repeat the same edits with different debug options. "
        "Every pair includes linking. One block pairs a run of each tool with the same edit sequence. "
        "Each tool took every position once. We compare the observed minimum and maximum ratios across blocks.",
        "Это повторные запуски 26 разных правок в трёх задачах на одном Ryzen 5 3600. "
        "Для sdktool и Qt Quick одни и те же правки повторили с отладочной информацией и без неё. "
        "Линковка входит в каждое время. В одном круге все компиляторы получают одинаковую серию правок. "
        "За все круги каждый побывал на каждой позиции по одному разу. В таблице минимум и максимум ускорения по кругам."),""])
    result+=[say(
        "| Input | Blocks | Clean vs GCC | All edits vs GCC | Clean vs exp2 | All edits vs exp2 | Faster edits vs exp2 |",
        "| Задача | Круги | С нуля к GCC | Серия правок к GCC | С нуля к exp2 | Серия правок к exp2 | Правок быстрее exp2 |"),
        "|---|---:|---:|---:|---:|---:|---:|"]
    for name,stats in records.items():
        title,n,_=PROJECTS[name]
        cells=[span(stats[side][op]) for side in ("plain","default") for op in ("clean","series")]
        result.append("| "+" | ".join((title,str(n),*cells,
                             str(stats["default"]["wins"])+"/"+str(stats["default"]["count"])))+" |")
    result.extend(["",say(
        "Each ratio is reference time divided by lab4 time. Below 1× means slower. The edit series excludes "
        "the initial build and session shutdown. QtConcurrent starts more slowly than exp2. "
        "These short experiments cannot establish the effect on a full Qt tree or predict an arbitrary edit. "
        "The [8,691-compilation run](../qt6/) used exp2 alone for igcc.",
        "Каждое ускорение равно времени сравниваемого компилятора, делённому на время lab4. Ниже 1× означает замедление. "
        "Серия правок исключает первую сборку и закрытие сеанса. На QtConcurrent чистая сборка медленнее exp2. "
        "По этим данным нельзя предсказать время любой правки или ускорение на всём Qt. "
        "В [полной сборке из 8 691 компиляции](../qt6/#по-русски) проверяли обычный exp2."),"",
        say("[Setup and absolute times](../../debug/RESULTS.md) · [Raw reports](../../debug/results/)",
            "[Условия и время в секундах](../../debug/RESULTS.md#по-русски) · [Исходные измерения](../../debug/results/)"),
        ""])
    return "\n".join(result)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--write",action="store_true")
    opts=cli.parse_args()
    result=summarize()
    contents=page(result,False)+"\n"+page(result,True)
    out=HERE/"README.md"
    if opts.write:
        out.write_text(contents)
    require(out.read_text()==contents,"regenerate repeatability report")
    print("18 paired clean builds and 170 edits with both controls")
