#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recheck the private generations. Explain changes only AFTER exact comparisons."""
from argparse import ArgumentParser
from collections import defaultdict
import gzip
import json
from pathlib import Path
import struct

# Load the local verifier before the experiment helpers prepend their directories.
from verify import validate
from slots import AFTER, BEFORE, LOGS, Slots, canonical, digest, need, owned, proof, shard
import labels


def elf_sections(raw):
    """Classify payload differences in the expected x86-64 relocatable ELF format."""
    eh = struct.Struct("<16sHHIQQQIHHHHHH")
    sh = struct.Struct("<IIQQQQIIQQ")
    ident, typ, arch, _, _, _, offset, _, _, _, _, size, count, strings = eh.unpack_from(raw)
    need(ident.startswith(b"\x7fELF\x02\x01") and typ==1 and arch==62, "unexpected object")
    need(size==sh.size and 0<strings<count and offset+count*size<=len(raw), "section headers")
    headers = [sh.unpack_from(raw,offset+i*size) for i in range(count)]
    def payload(header):
        start,length = header[4:6]
        if header[1]==8:  # SHT_NOBITS
            return (length,None)
        need(start+length<=len(raw), "section range")
        return (length,raw[start:start+length])
    names = payload(headers[strings])[1]
    need(headers[strings][1]==3 and names, "section names")
    sections = defaultdict(list)
    for h in headers[1:]:
        end = names.index(b"\0",h[0])
        name = names[h[0]:end]
        flags = h[2]
        if h[1] in (4,9):
            kind = "relocations"
        elif flags & 4:
            kind = "executable"
        elif flags & 2:
            kind = "allocated-data"
        elif name.startswith((b".debug",b".zdebug")):
            kind = "debug"
        else:
            kind = "other"
        # Preserve repeated section order within each name, e.g. COMDAT groups.
        sections[(kind,name)].append(payload(h))
    return sections


def elf_difference(a,b):
    old,new = elf_sections(a),elf_sections(b)
    return sorted({key[0] for key in set(old)|set(new) if old.get(key)!=new.get(key)})


def audit(work):
    report = (work/"report.json.gz").read_bytes()
    data = json.loads(gzip.decompress(report))
    validate(data)
    cache = Slots(work/"slots")
    index = cache.load()
    need(index["context"]==data["context"] and index["rows"].keys()==data["rows"].keys(),
         "different generation")
    refs = {digest(canonical(index))}
    contents = {}
    expected = {True:set(),False:set()}
    def fetch(pin):
        value = cache.get(pin)
        refs.add(pin)
        contents[pin] = len(value)
        return value
    def slot(key, old, record, outcome):
        expected[old].add(key)
        path = shard(cache.before if old else cache.after,key)
        raw = owned(path)
        if old:
            need(index["lookup"][key]==digest(raw), "initial slot")
        meta = json.loads(raw)
        need(canonical(meta)==raw and meta["command"]==key and meta["format"]==1
             and meta["old"] is old, "slot identity")
        if old:
            need(all(meta[k]==record[k] for k in ("sequence","visits","rule")), "report mismatch")
        if "parts" not in meta:
            need(meta["rule"]!="candidate", "empty hit")
            return None
        pins = meta["parts"]
        need(set(pins)==set(LOGS)|{"product","dep","selected"}, "slot components")
        need(pins["product"]==outcome["output"] and pins["dep"]==outcome["deps"]
             and pins["selected"]==(BEFORE if old else AFTER), "wrong bytes")
        parts = {k:fetch(v) for k,v in pins.items()}
        evidence = proof(parts["selected"],tuple(meta["origin"]),parts)
        need(all(meta[k]==v for k,v in evidence.items()), "feature trace")
        return parts["product"],parts["dep"]
    changed, unavailable = {},[]
    compared = 0
    for name,row in data["rows"].items():
        key = data["context"]["actions"][name]
        need(all(row[k]==v for k,v in index["rows"][name].items()), "different initial record")
        a = slot(key,True,row,row["initial"])
        if row["decision"]=="candidate":
            need(a is not None and row["initial"]==row["final"], "lost original")
            continue
        b = slot(key,False,row,row["final"])
        if a is None or b is None:
            unavailable.append(name)
            continue
        compared += 1
        result = dict(product=a[0]!=b[0], deps=a[1]!=b[1])
        need(result["product"]==(name in data["summary"]["changed_products"]) and
             result["deps"]==(name in data["summary"]["changed_deps"]), "effect mismatch")
        if result["product"]:
            if data["context"]["kind"]=="assembly":
                result.update(labels.compare(a[0],b[0]))
            else:
                result["elf_payloads"] = elf_difference(a[0],b[0])
        if result["product"] or result["deps"]:
            changed[name] = result
    def keys(folder):
        return {p.parent.name+p.name for p in folder.glob("*/*")}
    need(keys(cache.before)==expected[True]==set(index["lookup"]) and
         keys(cache.after)==expected[False] and keys(cache.blobs)==refs, "unexpected private files")
    contents[digest(canonical(index))] = len(canonical(index))
    need(data["blobs"]==len(contents) and data["blob_bytes"]==sum(contents.values()), "store size")
    need(not (set(unavailable)&(set(data["summary"]["changed_products"])|
                               set(data["summary"]["changed_deps"]))), "missing changed bytes")
    return dict(format=1,report=digest(report),script=digest(Path(__file__).read_bytes()),
                labels=digest(Path(labels.__file__).read_bytes()),changed=changed,
                pairs=compared,unavailable=sorted(unavailable))


if __name__=="__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("work",type=Path)
    p.add_argument("out",type=Path)
    args = p.parse_args()
    result = audit(args.work)
    with args.out.open("x") as f:
        json.dump(result,f,sort_keys=True,indent=2)
        f.write("\n")
    print(result)
