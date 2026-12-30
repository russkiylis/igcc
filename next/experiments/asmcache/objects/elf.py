# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only ELF64 little-endian x86-64 object inspection, including large section tables."""
from collections import Counter,defaultdict
from struct import Struct
from typing import NamedTuple

HEADER=Struct("<16sHHIQQQIHHHHHH")
SECTION=Struct("<IIQQQQIIQQ")
SYMBOL=Struct("<IBBHQQ")
RELA=Struct("<QQq")
U32=Struct("<I")
PROGBITS,SYMTAB,STRTAB,SHT_RELA,NOBITS,REL,GROUP,SHNDX=1,2,3,4,8,9,17,18
XINDEX=65535
EXEC=4


def require(ok,why):
    if not ok:
        raise ValueError(why)


class Section(NamedTuple):
    name: int
    kind: int
    flags: int
    addr: int
    offset: int
    size: int
    link: int
    info: int
    align: int
    stride: int


class Symbol(NamedTuple):
    name: bytes
    info: int
    other: int
    section: int
    value: int
    size: int


class Relocation(NamedTuple):
    offset: int
    symbol: int
    kind: int
    addend: int
    position: int


def string(table,i):
    require(0<=i<len(table),"string offset")
    end=table.find(b"\0",i)
    require(end>=i,"unterminated string")
    return table[i:end]


class Object:
    def __init__(self,data):
        self.raw=data
        require(HEADER.size<=len(data)<1<<29,"ELF size")
        ident,kind,cpu,version,_,_,sh,_,hs,_,pn,ss,count,names=HEADER.unpack_from(data)
        require(ident[:7]==b"\x7fELF\x02\x01\x01" and kind==1 and cpu==62 and version==1
                and hs==HEADER.size and ss==SECTION.size and pn==0,"expected ELF64 x86-64 ET_REL")
        require(hs<=sh<=len(data)-ss,"section table offset")
        zero=Section(*SECTION.unpack_from(data,sh))
        require(not zero.kind,"missing null section")
        self.extended=not count or names==XINDEX
        if not count:
            count=zero.size
        if names==XINDEX:
            names=zero.link
        require(0<names<count<=1000000 and sh+ss*count<=len(data),"section table length")
        self.sections=[Section(*SECTION.unpack_from(data,sh+i*ss)) for i in range(count)]
        self.relas=defaultdict(list)
        self.relocations=0
        tabs=[]
        indices=[]
        for i,sec in enumerate(self.sections[1:],1):
            require(sec.kind!=REL and (sec.kind==NOBITS or sec.offset+sec.size<=len(data)),
                    "unsupported REL or truncated section")
            if sec.kind==SYMTAB:
                tabs.append(i)
            elif sec.kind==SHNDX:
                indices.append(i)
            elif sec.kind==SHT_RELA:
                require(0<sec.info<count and sec.stride==RELA.size and not sec.size%RELA.size,
                        "malformed RELA section")
                self.relas[sec.info].append(i)
                self.relocations+=sec.size//RELA.size
        require(self.sections[names].kind==STRTAB and len(tabs)==1 and len(indices)<=1,
                "expected one ordinary symbol table")
        self.names=self.payload(names)
        self.tab=tabs[0]
        symbols=self.sections[self.tab]
        require(0<symbols.link<count and self.sections[symbols.link].kind==STRTAB and
                symbols.stride==SYMBOL.size and not symbols.size%SYMBOL.size,"bad symbol table")
        strings=self.payload(symbols.link)
        size=symbols.size//SYMBOL.size
        require(0<size<=2000000,"unsupported symbol count")
        extra=None
        if indices:
            idx=self.sections[indices[0]]
            require(idx.link==self.tab and idx.size==size*4 and idx.stride==4,"bad symbol indices")
            extra=idx.offset
        self.symbols=[]
        for i in range(size):
            n,info,other,section,value,length=SYMBOL.unpack_from(data,symbols.offset+SYMBOL.size*i)
            if section==XINDEX:
                require(extra is not None,"missing extended symbol indices")
                section=U32.unpack_from(data,extra+4*i)[0]
                require(0<section<count,"extended symbol section")
            else:
                require(section<count or section in (0xfff1,0xfff2),"unknown symbol section")
            self.symbols.append(Symbol(string(strings,n),info,other,section,value,length))
        for i,sec in enumerate(self.sections[1:],1):
            if sec.kind==GROUP:
                require(sec.link==self.tab and sec.info<size and sec.size>=4 and sec.size%4==0,
                        "bad group signature")
            if sec.kind==SHT_RELA:
                require(sec.link==self.tab,"unrelated relocation table")

    def payload(self,i):
        sec=self.sections[i]
        return b"" if not i or sec.kind==NOBITS else self.raw[sec.offset:sec.offset+sec.size]

    def name(self,i):
        return string(self.names,self.sections[i].name)

    def single(self,name):
        found=[i for i,x in enumerate(self.symbols) if x.name==name]
        require(len(found)==1,"missing or ambiguous symbol")
        return found[0]

    def reloc(self,i):
        sec=self.sections[i]
        require(sec.kind==SHT_RELA,"expected RELA")
        size=self.sections[sec.info].size
        for at in range(sec.offset,sec.offset+sec.size,RELA.size):
            offset,info,addend=RELA.unpack_from(self.raw,at)
            require(info>>32<len(self.symbols) and offset<size,"relocation outside section")
            yield Relocation(offset,info>>32,info&0xffffffff,addend,at)

    def function(self,name):
        f=self.symbols[self.single(name)]
        require(f.info&15==2 and f.size and 0<f.section<len(self.sections),"missing function extent")
        sec=self.sections[f.section]
        require(sec.kind==PROGBITS and sec.flags&EXEC and not sec.flags&0x800
                and not sec.addr and f.value+f.size<=sec.size,"unsupported function section")
        return f

    def inside(self,f):
        return sorted((rec for i in self.relas.get(f.section,()) for rec in self.reloc(i)
                       if f.value<=rec.offset<f.value+f.size),key=lambda item:item.offset)

    def inventory(self):
        return dict(bytes=len(self.raw),sections=len(self.sections),symbols=len(self.symbols),
                    relocations=self.relocations,extended_sections=self.extended,
                    symbol_indices=any(s.kind==SHNDX for s in self.sections),
                    groups=sum(s.kind==GROUP for s in self.sections))


def category(obj,i):
    s=obj.sections[i]
    if s.kind==SHT_RELA:
        return "rela"
    if s.flags&EXEC:
        return "code"
    if s.kind in (SYMTAB,SHNDX):
        return "symbols"
    if s.kind==GROUP:
        return "group"
    if s.kind==STRTAB:
        return "strings"
    if obj.name(i).startswith((b".eh_frame",b".gcc_except_table")):
        return "exceptions"
    return "other"


def compare(old,new):
    """Count changes in file order. Never infer semantic identity from an index alone."""
    a,b=old.raw,new.raw
    changed=Counter()
    rel=Counter()
    moved=resized=unknown=0
    for i in range(1,min(len(old.sections),len(new.sections))):
        x,y=old.sections[i],new.sections[i]
        moved+=x.offset!=y.offset
        resized+=x.size!=y.size
        if (old.name(i),x.kind,x.flags,x.link,x.info,x.align,x.stride)!=(
                new.name(i),y.kind,y.flags,y.link,y.info,y.align,y.stride):
            unknown+=1
            continue
        if old.payload(i)==new.payload(i):
            continue
        changed[category(old,i)]+=1
        if x.kind==SHT_RELA:
            if x.size!=y.size:
                rel["resized_sections"]+=1
                continue
            for u,v in zip(old.reloc(i),new.reloc(i),strict=True):
                if u[:4]!=v[:4]:
                    rel["changed_entries"]+=1
                    for name in ("offset","symbol","kind","addend"):
                        if getattr(u,name)!=getattr(v,name):
                            rel[name]+=1
                    if old.symbols[u.symbol].name!=new.symbols[v.symbol].name:
                        rel["different_name"]+=1
    return dict(identical=a==b,length_delta=len(b)-len(a),moved_sections=moved,
                resized_sections=resized,unpaired_sections=unknown+abs(len(old.sections)-len(new.sections)),
                changed_payloads=dict(changed),relocation_fields=dict(rel))
