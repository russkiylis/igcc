# SPDX-License-Identifier: GPL-3.0-or-later
"""Private Linux-only job scheduler for the Qt disk cache experiment."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import re
import subprocess
import sys
from time import monotonic_ns as now

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"featurelink"))
import linked_dates as linked
from linked_dates import canonical, configure, digest, m, native, need, read, Slots, wide
import body_pair
import check_results as original

OBJ = Path("objects")
LOG = Path("logs")
PREFIX = b"file.o: "
CHANNELS = ("IGCC_EXPERIMENT_REGIONS", "IGCC_EXPERIMENT_SEARCH", "IGCC_EXPERIMENT_FEATURES")
RULES = {"candidate":41, "observed":3, "visit-count":3}


def member(src):
    need(re.fullmatch(r"\w+\.cpp",src.name,re.ASCII), "unexpected input name")
    return OBJ/src.with_suffix(".o").name


def stage(src,log):
    need(log in native.LOGS, "unrecognized compiler stream")
    return LOG/(member(src).stem+"."+log)


def dep_target(src,raw,*,restore):
    # The serial parser requires file.o. Keep the original dependency list
    # (including all line breaks) and restore the exact target for this job.
    name = str(member(src)).encode()+b": "
    old,new = (PREFIX,name) if restore else (name,PREFIX)
    need(raw.startswith(old), "wrong dependency target")
    result = new+raw[len(old):]
    need(m.dependencies(raw if restore else result)[0].resolve()==src.resolve(),
         "wrong dependency source")
    return result


def scripts():
    base = linked.HERE
    paths = [HERE/"jobs.py", HERE/"parallel.py", base/"linked_dates.py",
             base/"body_pair.py", base/"check_results.py"]
    return {**m.scripts(), **{p.name:digest(read(p)[0]) for p in paths}}


class Plan:
    def __init__(self,base):
        self.base = base
        self.flags,self.tool,self.header = base.flags,base.tool,base.header

    def command(self,src,trace):
        old = self.base.command(src,trace)
        need(old[-8:]==["-MD","-MF","file.d","-MT","file.o",str(src),"-o","file.o"],
             "unsupported output flags")
        path = member(src)
        return [*old[:-8],"-MD","-MF",str(path.with_suffix(".d")),"-MT",str(path),
                str(src),"-o",str(path)]

    def env(self,src,trace):
        env = self.tool.env.copy()
        need(all(k not in env for k in CHANNELS), "unexpected trace configuration")
        if trace:
            env.update({key:str(stage(src,log)) for key,log in zip(CHANNELS,native.LOGS,strict=True)})
        return env


def setup(a):
    base,sources,ctx = configure(a)
    test = Plan(base)
    need(ctx["kind"]=="object" and not ctx["skipped"] and
         len(sources)==len(set(map(member,sources)))==47, "incomplete target")
    actions = {s.name:m.slots.action(test,s) for s in sources}
    need(len(set(actions.values()))==47, "ambiguous command")
    # Include the per-job trace destinations in the generation binding as
    # well as the two exact compiler invocations already in each slot key.
    env = {s.name:digest(canonical(test.env(s,True))) for s in sources}
    return test,sources,dict(ctx,actions=actions,trace_env=env,scripts=scripts())


def compile_one(test,src,trace):
    path = member(src)
    outputs = [path,path.with_suffix(".d")]
    if trace:
        outputs.extend(stage(src,log) for log in native.LOGS)
    need(all(not p.exists() and not p.is_symlink() for p in outputs), "occupied job path")
    with subprocess.Popen(test.command(src,trace),env=test.env(src,trace),stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE) as child:
        start = now()
        try:
            stdout,stderr = child.communicate(timeout=300)
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            raise
        end = now()
    need(not child.returncode and not stdout and not stderr,
         ("compiler failed",src.name,child.returncode,stderr[:160]))
    return start,end


def restore(cache,src,payload):
    key,dep = payload
    obj = cache.get(key)
    path = member(src)
    with path.open("xb") as f:
        f.write(obj)
    with path.with_suffix(".d").open("xb") as f:
        f.write(dep_target(src,dep,restore=True))


def publish(cache,test,src,seed):
    """A single coordinator feeds completed jobs to the existing single-writer store."""
    obj = read(member(src),512<<20)[0]
    dep = dep_target(src,read(member(src).with_suffix(".d"))[0],restore=False)
    # No compiler uses the serial log names. Do not use chdir or globals
    # in a worker, even while recording a miss.
    moved = []
    try:
        for name in native.LOGS:
            path = Path(name)
            need(not path.exists() and not path.is_symlink(), "occupied log path")
            stage(src,name).rename(path)
            moved.append(path)
        return cache.publish(test,src,(0,b"",obj,dep),seed)
    finally:
        for path in moved:
            path.unlink()


def peak(spans):
    """Overlapping Popen lifetimes measured from spawn to wait (not CPU utilisation)."""
    events = []
    for start,end in spans:
        need(type(start) is int and type(end) is int and 0<=start<end, "invalid job interval")
        events.extend(((start,1),(end,-1)))
    high = active = 0
    for _,change in sorted(events):
        active += change
        high = max(active,high)
    return high


def build(test,sources,jobs,*,hits=None,old=None,new=None,seed=False):
    """Launch up to jobs independent compilations, then retire outputs in source order."""
    OBJ.mkdir(mode=0o700)
    LOG.mkdir(mode=0o700)
    hits = hits or {}
    need(seed==(new is not None and old is None) and (not hits or old is not None),
         "invalid job mode")
    need(len(set(map(member,sources)))==len(sources) and set(hits)<=set(sources),
         "duplicate or unknown work")
    pins,rules,spans = {},{},{}
    # Dispatch the misses first. The single coordinator restores completed
    # objects and publishes misses while subprocesses are running.
    start = now()
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        pending = {pool.submit(compile_one,test,s,new is not None):s for s in sources if s not in hits}
        for src,payload in hits.items():
            restore(old,src,payload)
        for task in as_completed(pending):
            src = pending[task]
            begin,end = task.result()
            spans[src.name] = [begin-start,end-start]
            if new is not None:
                pin,proof = publish(new,test,src,seed)
                pins[m.slots.action(test,src)] = pin
                rules[src.name] = proof["rule"]
    need(not any(LOG.iterdir()), "unexpected compiler logs")
    LOG.rmdir()
    high = peak(spans.values())
    need(high<=jobs and (high>=2 or min(len(spans),jobs)<2), "not a parallel group")
    return dict(intervals=spans,peak=high),pins,rules


def manifest(sources):
    expected = set()
    ids = {}
    for src in sources:
        obj = member(src)
        dep = obj.with_suffix(".d")
        expected.update((obj,dep))
        data = read(obj,512<<20)[0]
        raw = read(dep)[0]
        need(data.startswith(b"\x7fELF") and
             dep_target(src,dep_target(src,raw,restore=False),restore=True)==raw,
             "invalid compiler products")
        ids[src.name] = [digest(data),digest(raw)]
    need(set(OBJ.iterdir())==expected, "unexpected output file")
    return ids


def compare_directories(left,right):
    need({p.name for p in left.iterdir()}=={p.name for p in right.iterdir()}, "output names")
    for path in left.iterdir():
        need(read(path,512<<20)[0]==read(right/path.name,512<<20)[0],
             ("different output",path.name))


def census(rules):
    need(dict(Counter(rules.values()))==RULES and rules[body_pair.BODY]!="candidate",
         "unexpected Qt decisions")
