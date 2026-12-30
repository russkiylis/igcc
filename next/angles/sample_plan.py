#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Observe groups chosen by the staged CLI without invoking any database command."""
from collections import defaultdict
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

CODES={"literal":"L","nested":"N","qml":"Q","single":"S"}


def observe(tool,directory,minimum,guards,angles):
    api=runpy.run_path(str(tool))
    select=api["planner"].select
    captured=[]
    def retain(*args,**kw):
        tasks=select(*args,**kw)
        captured.append((args[0],tasks))
        return tasks
    args=[str(directory),"--json","--assume-igxx","--minimum",str(minimum)]
    if guards:
        args.append("--guards")
    if angles:
        args.append("--angles")
    output=StringIO()
    with patch.object(api["planner"],"select",retain),redirect_stdout(output):
        if api["main"](args):
            raise ValueError("planner failed")
    (rows,tasks),=captured
    selected={item.output:item for item in tasks.values()}
    if len(selected)!=len(tasks):
        raise ValueError("ambiguous output")
    labels=[]
    groups=defaultdict(list)
    plan,editor=api["plan"],api["editor"]
    for i,row in enumerate(rows):
        task=selected.get(row["output"])
        if task is None:
            labels.append(".")
            continue
        label="G" if isinstance(task,api["Guarded"]) else CODES[task.mode]
        if label=="S":
            try:
                editor.boundary(plan.regular(task.path,plan.MAX_SOURCE,editor.LIMIT+1))
            except (ValueError,OSError):
                label="X"
        else:
            groups[task.group].append(i)
        labels.append(label)
    return dict(labels="".join(labels),groups=sorted(sorted(group) for group in groups.values()),
                command=json.loads(output.getvalue()))


if __name__=="__main__":
    _,tool,path,n,g,a=sys.argv
    print(json.dumps(observe(Path(tool),Path(path),int(n),bool(int(g)),bool(int(a))),sort_keys=True))
