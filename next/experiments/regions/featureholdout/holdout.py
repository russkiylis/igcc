# SPDX-License-Identifier: GPL-3.0-or-later
"""Record before choosing an edit. Recognize a single, unobserved Qt configuration switch."""
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"featureparallel"))
import jobs as j
from jobs import canonical, digest, m, need, read

KIND = "qt-feature-pre-edit-v1"
NAME = re.compile(rb"QT_FEATURE_[A-Za-z0-9_]{1,200}")
FIXED = ("-std=gnu++20","-O0","-g","-fPIC","-frandom-seed=regions","-Werror=date-time",
         "-DQT_CORE_LIB","-DQT_GUI_LIB","-fdiagnostics-color=never")
INVALID = (OSError,ValueError,KeyError,TypeError,IndexError,OverflowError,RecursionError)


def definitions(data):
    """Only plain, unique one-line +/-1 definitions. Never interpret arbitrary preprocessing."""
    need(data and data.endswith(b"\n") and len(data)<=1<<20 and data.isascii(),"header shape")
    result = {}
    for line in data.split(b"\n"):
        if not line:
            continue
        match = j.native.gate.DEFINE.fullmatch(line)
        need(match and match[1] not in result,"unknown or duplicate definition")
        result[match[1]] = match[2]
    need(result,"empty configuration")
    return result


def flip(data,key):
    """Construct an edit for a test. Lookup itself infers the key from the byte difference."""
    if isinstance(key,str):
        key = key.encode("ascii")
    need(NAME.fullmatch(key),"invalid feature name")
    entries = definitions(data)
    need(key in entries,"feature absent")
    prefix = b"#define "+key+b" "
    old = entries[key]
    return data.replace(prefix+old+b"\n",prefix+(b"1" if old==b"-1" else b"-1")+b"\n")


def classify(before,after):
    """Return (kind,key). Unsupported edits must be rebuilt normally."""
    if before==after:
        return "unchanged",None
    try:
        old,new = definitions(before),definitions(after)
        need(old.keys()==new.keys(),"changed set")
        key, = (name for name in old if old[name]!=new[name])
        need(flip(before,key)==after,"more than a sign flip")
    except INVALID:
        return "unsupported-edit",None
    return "feature",key


def evidence(selected,key,origin,logs):
    m.slots.regions(logs["events"])
    prefix = b"f %d %d "%origin
    occurrences = [line for line in logs["events"].splitlines() if line.startswith(prefix)]
    history = m.slots.parse(logs["features.log"])
    if occurrences!=[prefix+str(len(selected)).encode()]:
        return "visit-count"
    return m.slots.history(history,key,origin)


def action(test,src):
    """Bind the full, supported CMake invocation. The future change is deliberately absent."""
    flags = tuple(test.flags)
    need(flags[:len(FIXED)]==FIXED and all(re.fullmatch(r"-(?:I|isystem)/[-+a-zA-Z0-9_./]+",f)
         for f in flags[len(FIXED):]),"unsupported compiler options")
    obj = test.outputs[src]
    need(src.is_absolute() and not obj.is_absolute() and ".." not in obj.parts and
         obj.name==src.name+".o","unsupported object")
    tool = test.tool
    env = test.env(src,False)
    need(env==tool.env==dict(PATH="/usr/bin:/bin",LC_ALL="C",SOURCE_DATE_EPOCH="1750000000",
                             TMPDIR=str(Path.cwd())),"unsupported environment")
    trace = test.env(src,True)
    need(trace==dict(env,**{k:str(j.stage(src,log)) for k,log in
                           zip(j.CHANNELS,j.native.LOGS,strict=True)}),"unexpected trace environment")
    images = tool.identities
    need(set(images)=={"base","trace","base_cc1plus","trace_cc1plus","assembler"} and
         all(m.slots.HEX.fullmatch(value) for value in images.values()) and
         images["base"]!=images["trace"] and images["base_cc1plus"]!=images["trace_cc1plus"],
         "unsupported toolchain")
    commands = []
    for instrument,driver in ((False,tool.ref),(True,tool.trial)):
        args = test.command(src,instrument)
        need(args==[str(driver),*flags,"-MD","-MT",str(obj),"-MF",str(obj)+".d",
                    "-o",str(obj),"-c",str(src)],"different driver invocation")
        commands.append(args)
    return digest(canonical([KIND,commands,images,env,trace,str(Path.cwd()),str(test.header)]))


class Store(j.Slots):
    """Single writer. Only publish the ready index after an independent pre-edit control."""
    def __init__(self,root,create=False):
        super().__init__(root,create)
        self.entries = {}

    def publish(self,test,src,result,old):
        """Called by the Ninja controller with the normalized depfile and private trace logs."""
        need(old is True, "only a pre-edit generation may be recorded")
        reason = j.wide.reason(result[:2])
        try:
            need(not reason,"unclean command")
            command = action(test,src)
            product,dep = result[2:]
            need(product.startswith(b"\x7fELF") and m.dependencies(dep)[0].resolve()==src,
                 "unexpected compiler products")
            logs = {name:read(Path(name))[0] for name in j.native.LOGS}
            before,stamp,origin = m.direct.inspect(m.direct.queries(logs["search"]),dep,test.header)
            m.slots.regions(logs["events"])
            m.slots.parse(logs["features.log"])
            parts = dict(logs,selected=before,dep=dep,product=product)
            entry = dict(origin=list(origin),stamp=stamp,parts={k:self.put(v) for k,v in parts.items()})
        except INVALID:
            return None,{"rule":reason or "unsupported-input"}
        need(command not in self.entries,"duplicate command")
        self.entries[command] = entry
        return digest(canonical(entry)),{"rule":"captured"}

    def seal(self,test,sources,reference):
        """reference maps source names to object and original depfile hashes from plain GCC."""
        need(set(reference)=={s.name for s in sources} and len(sources)==len(reference),"control scope")
        checked = {}
        for src in sources:
            try:
                command = action(test,src)
            except INVALID:
                continue
            if command not in self.entries:
                continue
            entry = self.entries[command]
            parts = entry["parts"]
            dep = test.target(src,self.get(parts["dep"]),restore=True)
            need([digest(self.get(parts["product"])),digest(dep)]==reference[src.name],
                 "independent GCC disagrees with seed")
            checked[command] = entry
        need(checked==self.entries,"unaccounted seed entry")
        state = dict(format=1,kind=KIND,entries=checked)
        self.commit(state)
        return digest(canonical(state))


def decide(store,test,src,entry,current,inspection):
    parts = entry["parts"]
    selected = store.get(parts["selected"])
    kind,key = classify(selected,current)
    if kind=="unsupported-edit":
        return kind,None
    origin = tuple(entry["origin"])
    if kind=="feature":
        logs = {k:store.get(parts[k]) for k in ("events","features.log")}
        refused = evidence(selected,key,origin,logs)
        if refused:
            return refused,None
    dep = store.get(parts["dep"])
    need(m.dependencies(dep)[0].resolve()==src,"source mismatch")
    names = tuple(m.direct.queries(store.get(parts["search"])))
    actual,stamp,seen = inspection.inspect(m.shared.Request(names,dep))
    if actual!=current or seen!=origin or stamp!=entry["stamp"]:
        return "changed-input",None
    # Check both outputs before handing a candidate to the launcher. It
    # repeats the object check on actual restore if the graph requests it.
    test.target(src,dep,restore=True)
    need(store.get(parts["product"]).startswith(b"\x7fELF"),"invalid object")
    return kind,(parts["product"],dep)


def lookup(store,test,sources,seal,*,frozen=False):
    """A missing payload always requests the ordinary compiler. No expected hit count."""
    def fallback(reason):
        return {src:(reason,None) for src in sources}

    if frozen is not True:
        return fallback("unfrozen")
    try:
        state = store.load()
        need(state["kind"]==KIND and digest(canonical(state))==seal,"different generation")
        current = read(test.header)[0]
        inspection = m.shared._Batch(test.header,None)
    except INVALID:
        return fallback("unavailable")
    results = {}
    for src in sources:
        try:
            command = action(test,src)
            entry = state["entries"].get(command)
            if entry is None:
                result = "unrecorded",None
            else:
                result = decide(store,test,src,entry,current,inspection)
        except INVALID:
            result = "unsupported-input",None
        results[src] = result
    return results
