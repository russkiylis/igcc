# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only selective candidate index. Requires external freezing and complete prior evidence."""
from dataclasses import dataclass
import os
from pathlib import Path
import stat
import sys

REGIONS = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REGIONS/"featureholdout"),str(REGIONS/"featurepaths")]
from paths import observe
import holdout as h
from holdout import canonical,digest,m,need,read

INVALID = h.INVALID+(RuntimeError,)


@dataclass(frozen=True)
class Stamp:
    route: object
    content: str | None = None
    effective: str | None = None
    mtime: int | None = None


def capture(path,selected):
    route = observe(path,frozen=True)
    if route.error is not None:
        return Stamp(route)
    st = os.stat(path)
    if stat.S_ISDIR(st.st_mode) or (st.st_dev,st.st_ino)==selected:
        return Stamp(route)
    need(stat.S_ISREG(st.st_mode) and st.st_size<=64<<20,"unsupported input")
    with open(path,"rb") as stream:
        data = stream.read()
        need(len(data)==st.st_size and m.direct.identity(st)==m.direct.identity(os.fstat(stream.fileno())),
             "file changed while reading")
    raw = digest(data)
    effective = digest(data[3:]) if data.startswith(b"\xef\xbb\xbf") else raw
    return Stamp(route,raw,effective,st.st_mtime_ns)


def admissible(selected,origin,events,history):
    """Compute all usable flags before a particular edit is selected."""
    m.slots.regions(events)
    prefix = b"f %d %d "%origin
    visits = [s for s in events.splitlines() if s.startswith(prefix)]
    if visits!=[prefix+str(len(selected)).encode()]:
        return ()
    stream = m.slots.parse(history)
    return tuple(key for key in h.definitions(selected) if h.NAME.fullmatch(key)
                 and m.slots.history(stream,key,origin) is None)


class Index:
    """Masks are scoped to the commands of one trusted, sealed generation."""
    def __init__(self,store,header,entries,*,frozen=False):
        need(frozen is True and entries,"missing frozen evidence")
        self.header = header
        self.cwd = os.getcwdb()
        self.owners = {}
        self.uses_mtime = {}
        self.features = {}
        self.payloads = {}
        self.old = None
        verifier = m.shared._Batch(header,None)
        self.selected = verifier.target
        header_now = read(header)[0]
        for slot,entry in entries.items():
            parts = entry["parts"]
            old = store.get(parts["selected"])
            if self.old is None:
                self.old = old
            need(old==self.old,"mixed selected headers")
            dep = store.get(parts["dep"])
            names = tuple(m.direct.queries(store.get(parts["search"])))
            now,stamp,origin = verifier.inspect(m.shared.Request(names,dep))
            need(now==header_now and stamp==entry["stamp"] and list(origin)==entry["origin"],
                 "stale prior trace")
            bit = 1<<len(self.payloads)
            self.payloads[slot] = (parts["product"],dep)
            for key in admissible(old,origin,store.get(parts["events"]),store.get(parts["features.log"])):
                self.features[key] = self.features.get(key,0)|bit
            # Preserve all spellings. Changing a source timestamp alone does
            # not invalidate that command, but can affect another command
            # that includes the same file as a header.
            listed = dep[8:-1].replace(b"\\\n",b" ").split()
            main = os.stat(listed[0])
            for path in {n[1:] for n in names}|set(listed):
                self.owners[path] = self.owners.get(path,0)|bit
                observed = verifier.paths.get(path)
                if observed is None:
                    observed = os.stat(path)
                if type(observed) is not int and (observed.st_dev,observed.st_ino)!=(main.st_dev,main.st_ino):
                    self.uses_mtime[path] = self.uses_mtime.get(path,0)|bit
        need(os.fsencode(header) in self.owners,"missing selected header")
        self.baseline = {p:capture(p,self.selected) for p in self.owners}
        need(read(header)[0]==header_now,"header drift")

    def evaluate(self,*,frozen=False):
        """An uncertain route stops the whole group. A known local difference cuts its owners."""
        if frozen is not True:
            return {}
        try:
            need(os.getcwdb()==self.cwd and m.shared._Batch(self.header,None).target==self.selected,
                 "different working directory or header")
            current = read(self.header)[0]
            kind,key = h.classify(self.old,current)
            if kind=="unsupported-edit":
                return {}
            slots = (1<<len(self.payloads))-1 if kind=="unchanged" else self.features.get(key,0)
            selected_hash = digest(current)
            for path,prior in self.baseline.items():
                owners = self.owners[path]
                if not (owners&slots):
                    continue
                now = capture(path,self.selected)
                if (now.route!=prior.route or now.content!=prior.content
                        or now.effective==selected_hash):
                    slots &= ~owners
                elif now.mtime!=prior.mtime:
                    slots &= ~self.uses_mtime.get(path,0)
            need(read(self.header)[0]==current,"concurrent input change")
            return {slot:payload for index,(slot,payload) in enumerate(self.payloads.items())
                    if (1<<index)&slots}
        except INVALID:
            return {}


class Native:
    """Honor the unchanged holdout command key, product type and output checks."""
    def __init__(self,store,test,seal,*,frozen=False):
        state = store.load()
        need(frozen is True and digest(canonical(state))==seal and state["kind"]==h.KIND,
             "different generation")
        need(all(store.get(row["parts"]["selected"])==read(test.header)[0]
                 for row in state["entries"].values()),"capture before the first edit")
        self.index = Index(store,test.header,state["entries"],frozen=frozen)
        self.seal = seal

    def hits(self,store,test,sources,*,frozen=False):
        if frozen is not True or test.header!=self.index.header:
            return {}
        try:
            state = store.load()
            need(digest(canonical(state))==self.seal,"generation drift")
            approved = self.index.evaluate(frozen=frozen)
            found = {}
            for src in sources:
                try:
                    cmd = h.action(test,src)
                    if cmd not in approved:
                        continue
                    pin,dep = approved[cmd]
                    parts = state["entries"][cmd]["parts"]
                    need(pin==parts["product"] and dep==store.get(parts["dep"]),"foreign payload")
                    need(m.dependencies(dep)[0].resolve()==src,"source mismatch")
                    test.target(src,dep,restore=True)
                    need(store.get(pin).startswith(b"\x7fELF"),"damaged product")
                    found[src] = (pin,dep)
                except INVALID:
                    continue
            return found
        except INVALID:
            return {}
