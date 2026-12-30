# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent inspection of the four-reference Clang fixture, never a production ELF reader."""
from pathlib import Path
import struct as s
from tempfile import TemporaryDirectory
from unittest import TestCase,main,skipUnless

import matrix as m

NAME=b"_Z6chooseILi33EEii"
OLD=b"_ZN5Utils8TriState7DefaultE"
NEW=b"_ZN5Utils8TriState7EnabledE"
THIRD=b"_ZN5Utils8TriState8DisabledE"
TARGETS=(OLD,NEW,THIRD)


def need(value):
    if not value:
        raise ValueError("unexpected test ELF")


def inspect(raw):
    # Resolve through sh_link, sh_info and the COMDAT signature independently
    # of elf.Object, section names, matching indices and RELA record order.
    need(raw[:6]==b"\x7fELF\x02\x01" and s.unpack_from("<HH",raw,16)==(1,62))
    table,=s.unpack_from("<Q",raw,40)
    stride,count=s.unpack_from("<HH",raw,58)
    need(stride==64 and 0<count<0xff00 and table+stride*count<=len(raw))
    sec=[s.unpack_from("<IIQQQQIIQQ",raw,table+stride*i) for i in range(count)]
    tab,=[i for i,h in enumerate(sec) if h[1]==2]
    sym=sec[tab]
    names=sec[sym[6]]
    need(names[1]==3 and sym[9]==24 and sym[5]%24==0)
    strings=raw[names[4]:names[4]+names[5]]
    entries=[]
    for at in range(sym[4],sym[4]+sym[5],24):
        pos,info,other,owner,start,size=s.unpack_from("<IBBHQQ",raw,at)
        name=strings[pos:strings.index(b"\0",pos)]
        entries.append((name,info,other,owner,start,size))
    idx,=[i for i,x in enumerate(entries) if x[0]==NAME]
    _,info,_,code,base,size=entries[idx]
    need(info&15==2 and 0<size<=sec[code][5]-base and sec[code][2]&0x204==0x204)
    group,=[h for h in sec if h[1]==17 and h[6]==tab and h[7]==idx]
    members=s.unpack_from("<"+"I"*(group[5]//4),raw,group[4])
    rel,=[i for i,h in enumerate(sec) if h[1]==4 and h[6]==tab and h[7]==code]
    need(members[0]==1 and code in members[1:] and rel in members[1:])
    h=sec[rel]
    need(h[9]==24 and h[5]==4*24 and h[2]&0x200)
    indices={name:i for i,(name,*_) in enumerate(entries) if name in TARGETS}
    need(len(indices)==sum(x[0] in TARGETS for x in entries))
    refs={}
    for at in range(h[4],h[4]+h[5],24):
        off,kind,symbol,add=s.unpack_from("<QIIq",raw,at)
        need(symbol<len(entries) and base<=off<=base+size-4 and off-base not in refs)
        target=entries[symbol]
        need(target[0] in indices and target[1]>>4==1 and target[3]==0 and add==-4)
        refs[off-base]=(target[0],kind,add,at)
    start=sec[code][4]+base
    return dict(indices=indices,refs=refs,table=table,code=code,rel=rel,sections=sec,
                text=raw[start:start+size],sym=sym,group=group)


def independent(a,b):
    # Retrospective identification uses two complete controls. The original
    # proposal in the test below receives only the old object and source ranges.
    x,y=inspect(a),inspect(b)
    need(x["text"]==y["text"] and x["refs"].keys()==y["refs"].keys())
    changed=[]
    for off,(name,kind,add,at) in x["refs"].items():
        after=y["refs"][off]
        need((kind,add)==after[1:3])
        if name!=after[0]:
            need(name==OLD and after[0]==NEW)
            changed.append(at)
    location,=changed
    copy=bytearray(a)
    s.pack_into("<I",copy,location+12,x["indices"][NEW])
    return bytes(copy),location+12


def reorder(raw,sections,records):
    x=inspect(raw)
    data=bytearray(raw)
    code,rel=x["code"],x["rel"]
    if records:
        begin=x["sections"][rel][4]
        blocks=[raw[i:i+24] for i in range(begin,begin+96,24)]
        data[begin:begin+96]=b"".join(reversed(blocks))
    if sections:
        # Swap just the member headers. Maintain all section index references
        # in this small fixture, including symbol st_shndx and group payloads.
        change={code:rel,rel:code}
        for i,h in enumerate(x["sections"]):
            at=x["table"]+64*change.get(i,i)
            original=x["table"]+64*i
            data[at:at+64]=raw[original:original+64]
            if h[1]==4:
                s.pack_into("<I",data,at+44,change.get(h[7],h[7]))
            if h[1]==17:
                for j in range(h[4]+4,h[4]+h[5],4):
                    k,=s.unpack_from("<I",raw,j)
                    s.pack_into("<I",data,j,change.get(k,k))
        h=x["sym"]
        for at in range(h[4]+6,h[4]+h[5],24):
            k,=s.unpack_from("<H",raw,at)
            s.pack_into("<H",data,at,change.get(k,k))
    return bytes(data)


@skipUnless(m.CLANG,"requires Clang with Linux x86-64 support")
class IndexChecks(TestCase):
    direct = False

    @classmethod
    def setUpClass(cls):
        tmp=TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root=Path(tmp.name)
        cls.pairs={}
        cls.cache={}
        for variant in ("first","first-seen","drop","drop-seen"):
            c=m.Case(variant,options=("-fno-addrsig",))
            records=[]
            outside=[]
            for rev in (False,True):
                asm,span,obj,native=m.emit(cls.root,c,rev)
                # Clang can emit different object metadata through its assembler
                # and direct object paths. Check each pair against its own exact
                # reference, then independently require the same function bytes
                # and resolved relocations across both paths.
                x,y=inspect(obj.raw),inspect(native.raw)
                need(x['text']==y['text'])
                def resolved(item):
                    return {off:ref[:3] for off,ref in item['refs'].items()}
                need(resolved(x)==resolved(y))
                outside.append((asm[:span.start()],asm[span.end():]))
                records.append((native.raw if cls.direct else obj.raw,m.body(span)))
            need(outside[0]==outside[1])
            cls.pairs[variant]=records

    def mini(self,source):
        if source not in self.cache:
            m.run(self.root,["-c","-x","assembler","-","-o","loads.o"],source)
            self.cache[source]=(self.root/"loads.o").read_bytes()
        return self.cache[source],0

    def proposal(self,name,raw):
        (_,left),(_,right)=self.pairs[name]
        edit=dict(symbol=m.p.digest(NAME),old=m.p.digest(left),new=m.p.digest(right))
        return m.p.proposal(m.elf.Object(raw),left,right,edit,self.mini)

    def test_first_and_last_references(self):
        for variant,((a,_),(b,_)) in self.pairs.items():
            x,y=inspect(a),inspect(b)
            if variant=="first":
                self.assertEqual(x["indices"][OLD],y["indices"][NEW])
                self.assertEqual(x["indices"][NEW],y["indices"][OLD])
                self.assertEqual(len(a),len(b))
            elif variant=="drop":
                self.assertIn(OLD,x["indices"])
                self.assertNotIn(OLD,y["indices"])
                self.assertLess(len(b),len(a))
            else:
                self.assertEqual(x["indices"],y["indices"])
            for headers,records in ((False,False),(True,False),(False,True),(True,True)):
                with self.subTest(case=variant,headers=headers,records=records):
                    old=reorder(a,headers,records)
                    new=reorder(b,headers,records)
                    expected,field=independent(old,new)
                    candidate,details=self.proposal(variant,old)
                    self.assertEqual(details["field_offset"],field)
                    self.assertEqual(candidate,expected)
                    self.assertEqual(candidate==new,variant.endswith("-seen"))

    def test_new_layout_alone_never_counts_as_exact(self):
        (a,_),(b,_)=self.pairs["first-seen"]
        candidate,_=self.proposal("first-seen",a)
        for modified in (reorder(b,True,False),reorder(b,False,True)):
            self.assertEqual(independent(a,modified)[0],candidate)
            self.assertNotEqual(candidate,modified)

    def test_corrupt_relas_and_owner(self):
        (a,_),(b,_)=self.pairs["first-seen"]
        x=inspect(a)
        head=x["table"]+64*x["rel"]
        refs=sorted(x["refs"].items())
        off=refs[0][1][3]
        for field,fmt,value in ((off,"Q",refs[1][0]),(off+8,"I",2),(off+16,"q",-3),
                                (off+12,"I",x["indices"][THIRD]),(head+44,"I",2)):
            data=bytearray(a)
            s.pack_into("<"+fmt,data,field,value)
            with self.subTest(field=field),self.assertRaises(ValueError):
                independent(bytes(data),b)
            with self.subTest(probe=field),self.assertRaises(ValueError):
                self.proposal("first-seen",bytes(data))

    def test_missing_group_membership(self):
        (a,_),(b,_)=self.pairs["drop-seen"]
        data=bytearray(a)
        x=inspect(a)
        h=x["group"]
        for i in range(h[4]+4,h[4]+h[5],4):
            if s.unpack_from("<I",data,i)[0]==x["rel"]:
                s.pack_into("<I",data,i,x["code"])
        with self.assertRaises(ValueError):
            independent(bytes(data),b)
        # The damaged group is outside the narrow reference checks.
        # The candidate must still fail a complete comparison.
        try:
            candidate,_=self.proposal("drop-seen",bytes(data))
        except ValueError:
            return
        self.assertNotEqual(candidate,b)


class DirectIndexChecks(IndexChecks):
    direct = True


if __name__=="__main__":
    main()
