#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay the historical CMake database with the exact runtime grouping and no generated files."""
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from edit_subfolders import wrap

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"review"))
import qt_edit as edit
from qt_groups import inputs,cost,require,kind


def compute():
    planner=edit.view.planner
    rows,times,_=inputs()
    record=json.loads(edit.RECORD.read_bytes())
    with TemporaryDirectory() as d:
        folder,assumed=edit.stage(Path(d).resolve(),rows)
        old=edit.selected(folder,assumed)
        with patch.object(planner,"routes_for",wrap(planner.routes_for,planner.Task)):
            new=edit.selected(folder,assumed)
        require(all(new[k]==v for k,v in old.items()),"lost a previous route")
        keys=set(new)-set(old)
        groups=Counter(new[k].group for k in keys)
        require(all(new[k].mode=="qml" for k in keys) and min(groups.values())>=3,"new groups")
        old_count=sum(t.mode=="qml" for t in old.values())
        indices=[i for i,r in enumerate(rows) if r["output"] in keys]
        require(all(kind(rows[i]["file"])=="qml-cache" and record["categories"][i]=="." for i in indices),
                "unexpected new candidate")
        saved=cost(indices,rows,times)
        total=cost(range(len(rows)),rows,times)
        print(old_count,"previous,",len(keys),"additional QML tasks in",len(groups),"new groups")
        print("historic igcc task time",f"{100*saved['ms']['igcc']/total['ms']['igcc']:.3f}%")
        return old_count,len(keys),len(groups),saved["ms"]["igcc"]


if __name__=="__main__":
    require(compute()==(834,198,22,286251),"changed coverage")
