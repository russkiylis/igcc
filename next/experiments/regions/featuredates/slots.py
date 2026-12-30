#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Single-writer, two-generation store for a pinned Qt feature experiment."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"featurewide"))
import wide
import native
from native import (HEX, LOGS, PINS, canonical, dependencies, digest,
                    direct, events, history, need, parse, private, read, regions)

KEY = b"QT_FEATURE_datestring"
BEFORE = PINS["header"]
AFTER = "4a111a9ca0a82cd728eadde0da992e06e201bbdc972fbd759aabf20b24de40e1"


def switch(data):
    line = b"#define "+KEY+b" 1\n"
    need(digest(data)==BEFORE and data.count(line)==1, "unexpected configuration header")
    changed = data.replace(line, b"#define "+KEY+b" -1\n")
    need(digest(changed)==AFTER, "unexpected successor")
    return changed


def action(test, src):
    return digest(canonical(["datestring-v1", test.command(src,True), test.command(src,False),
                             test.tool.identities, test.tool.env, str(Path.cwd()), str(test.header),
                             KEY.decode(), BEFORE, AFTER]))


def proof(header, target, raw):
    regions(raw["events"])
    prefix = b"f %d %d " % target
    visits = [s for s in raw["events"].splitlines() if s.startswith(prefix)]
    feature = parse(raw["features.log"])
    why = history(feature, KEY, target)
    if visits != [prefix+str(len(header)).encode()]:
        why = "visit-count"
    return dict(sequence=events(feature,KEY), visits=len(visits), rule=why or "candidate")


def shard(root, key, create=False):
    need(HEX.fullmatch(key), "invalid slot")
    private(root)
    parent = root/key[:2]
    if create:
        parent.mkdir(mode=0o700, exist_ok=True)
    private(parent)
    return parent/key[2:]


def owned(path, limit=512<<20):
    content, st = read(path,limit)
    need(st.st_nlink==1 and not st.st_mode & 0o077, "shared cache file")
    return content


class Slots:
    """One slot per command. Header snapshots, logs and products are content addressed."""
    def __init__(self, root, create=False):
        self.root = root
        self.blobs = root/"bytes"
        self.before = root/"before"
        self.after = root/"rebuilt"
        for folder in (root,self.blobs,self.before,self.after):
            if create:
                folder.mkdir(mode=0o700)
            private(folder)

    def unique(self, path, data):
        with path.open("xb") as f:
            f.write(data)
        path.chmod(0o600)

    def put(self, data):
        key = digest(data)
        p = shard(self.blobs,key,True)
        if p.exists():
            need(owned(p)==data, "changed shared content")
        else:
            self.unique(p,data)
        return key

    def get(self, key):
        data = owned(shard(self.blobs,key))
        need(digest(data)==key,"corrupt content")
        return data

    def commit(self, index):
        # The terminal pointer is written only after all compared seeds succeeded.
        key = self.put(canonical(index))
        self.unique(self.root/"ready",key.encode())

    def load(self):
        key = owned(self.root/"ready",64).decode("ascii")
        raw = self.get(key)
        index = json.loads(raw)
        need(canonical(index)==raw and index["format"]==1,"invalid generation")
        return index

    def publish(self, test, src, result, old):
        key = action(test,src)
        reason = wide.reason(result[:2])
        meta = dict(format=1, command=key, old=old)
        status = dict(sequence="", visits=0, rule=reason)
        if not reason:
            obj, dep = result[2:]
            need(dependencies(dep)[0].resolve()==src.resolve(), "wrong depfile")
            raw = {name:read(Path(name))[0] for name in LOGS}
            try:
                header, stamp, target = direct.inspect(direct.queries(raw["search"]),dep,test.header)
            except (ValueError,OSError):
                status["rule"] = "unsupported-input"
            else:
                need(digest(header)==(BEFORE if old else AFTER), "changed header on fill")
                status = proof(header,target,raw)
                raw.update(selected=header,dep=dep,product=obj)
                meta.update(origin=list(target),stamp=stamp,parts={n:self.put(b) for n,b in raw.items()})
        meta.update(status)
        data = canonical(meta)
        self.unique(shard(self.before if old else self.after,key,True),data)
        return digest(data),status

    def lookup(self, test, src, index):
        key = action(test,src)
        raw = owned(shard(self.before,key),64<<20)
        need(digest(raw)==index[key],"slot changed")
        meta = json.loads(raw)
        need(meta["command"]==key and meta["format"]==1 and meta["old"] is True,"slot mismatch")
        if "parts" not in meta:
            need(meta["rule"]!="candidate", "missing proof")
            return meta["rule"],None
        parts = meta["parts"]
        logs = {n:self.get(parts[n]) for n in LOGS}
        old = self.get(parts["selected"])
        expected = switch(old)
        target = tuple(meta["origin"])
        recorded = proof(old,target,logs)
        need(all(meta[n]==v for n,v in recorded.items()),"invalid provenance")
        if recorded["rule"]!="candidate":
            return recorded["rule"],None
        dep = self.get(parts["dep"])
        need(dependencies(dep)[0].resolve()==src.resolve(),"wrong source")
        actual, stamp, origin = direct.inspect(direct.queries(logs["search"]),dep,test.header)
        if origin!=target or stamp!=meta["stamp"] or actual!=expected:
            return "changed-input",None
        return "candidate",(parts["product"],dep)

    def restore(self,test,payload):
        pin,dep = payload
        obj = self.get(pin)
        test.output.write_bytes(obj)
        native.DEP.write_bytes(dep)
