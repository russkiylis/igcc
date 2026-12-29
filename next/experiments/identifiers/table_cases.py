#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the actual GNU lookup and statistics helper on fixed, non-growing tables."""
from argparse import ArgumentParser
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from hashlib import sha256
from replace import PIN,once

HEADER=r"""
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
struct identifier {unsigned hash_value, len; const unsigned char *str;};
using hashnode=identifier*;
enum ht_lookup_option {HT_NO_INSERT,HT_ALLOC};
struct cpp_hash_table {
  hashnode entries[8]{};
  unsigned nslots{8},nelements{},searches{},collisions{};
  int stack{};
  hashnode (*alloc_node)(cpp_hash_table*)=nullptr;
  void *(*alloc_subobject)(size_t)=std::malloc;
};
#define HT_LEN(t) ((t)->len)
#define HT_STR(t) ((t)->str)
#define DELETED ((hashnode) -1)
static void *obstack_copy0(int *,const unsigned char*,size_t) { std::abort(); }
static void ht_expand(cpp_hash_table*) { std::abort(); }
static hashnode make(cpp_hash_table*) {return new identifier;}
"""
MAIN=r"""
using lookup=hashnode (*)(cpp_hash_table*,const unsigned char*,size_t,unsigned,ht_lookup_option);
static int place(lookup fn, bool two) {
  cpp_hash_table ht;
  ht.alloc_node=make;
  const unsigned char a[]="a",i[]="i",q[]="q";
  identifier first{calc_hash(a,1),1,a},last{calc_hash(q,1),1,q};
  ht.entries[1]=two?DELETED:&first;
  ht.entries[2]=DELETED;
  ht.entries[3]=&last;
  ht.nelements=3;
  assert(fn(&ht,q,1,calc_hash(q,1),HT_ALLOC)==&last);
  assert(!fn(&ht,i,1,calc_hash(i,1),HT_NO_INSERT));
  hashnode added=fn(&ht,i,1,calc_hash(i,1),HT_ALLOC);
  assert(added==fn(&ht,i,1,calc_hash(i,1),HT_NO_INSERT));
  assert(fn(&ht,q,1,calc_hash(q,1),HT_ALLOC)==&last);
  int pos=0;
  while(pos<8 && ht.entries[pos]!=added) ++pos;
  assert(pos<8);
  std::free((void*)added->str);
  delete added;
  return pos;
}

int main(){
  assert(place(ht_lookup_with_hash,false)==4 && place(use_first,false)==2);
  assert(place(ht_lookup_with_hash,true)==2 && place(use_first,true)==1);
  assert(approx_sqrt(0.25)==0.625);
  assert(both_signs(0.25)>0.49999 && both_signs(0.25)<0.50001);
  printf("slots 4 -> 2, 2 -> 1; sqrt(0.25) %.3f -> %.3f\n",approx_sqrt(0.25),both_signs(0.25));
}
"""


def code(source):
    raw=(source/"libcpp/symtab.cc").read_bytes()
    macros=(source/"libcpp/include/symtab.h").read_bytes()
    if (sha256(raw).hexdigest()!=PIN or sha256(macros).hexdigest()!=
            "44711b95df747e070c150eab63ca6b5de19121ca39775ac99551df10691a8fe1"):
        raise ValueError("wrong libcpp")
    lines=raw.decode().splitlines(keepends=True)
    calc="".join(lines[40:51])
    defines="".join(macros.decode().splitlines(keepends=True)[89:91])
    lookup="".join(lines[97:177])
    root="".join(lines[350:369])
    fixed=once(lookup,"ht_lookup_with_hash (","use_first (")
    fixed=once(fixed,"if (deleted_index != table->nslots)\n\t\tdeleted_index",
                     "if (deleted_index == table->nslots)\n\t\tdeleted_index")
    square=once(root,"approx_sqrt (","both_signs (")
    square=once(square,"while (d > .0001);","while (d > .0001 || d < -.0001);")
    return "\n".join((HEADER,defines,calc,lookup,fixed,root,square,MAIN))


def exercise(source):
    with TemporaryDirectory() as d:
        src=Path(d)/"cases.cc"
        src.write_text(code(source))
        exe=Path(d)/"cases"
        subprocess.run(["c++","-std=c++17","-O2","-Wall","-Wextra","-Werror",src,"-o",exe],check=True)
        subprocess.run([exe],timeout=10,check=True)


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    exercise(p.parse_args().source)
