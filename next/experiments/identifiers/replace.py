#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate an isolated libcpp/symtab.cc from GNU GCC 16.2."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

HERE=Path(__file__).resolve().parent
PIN="006987dd5863baf9520478a27958f9d450fbf76b90eed3fe6917e6c7315ff1d9"


def once(s,key,value):
    if s.count(key)!=1:
        raise ValueError("unexpected libcpp context "+repr(key[:55]))
    return s.replace(key,value)


def generate(data):
    if sha256(data).hexdigest()!=PIN:
        raise ValueError("expected GCC 16.2.0 symtab.cc")
    s=data.decode()
    spot="/* Calculate the hash of the string STR of length LEN.  */"
    s=once(s,spot,(HERE/"recent.inc").read_text()+"\n"+spot)
    s=once(s,"  return table;","  igcc_id_open (table, order);\n  return table;")
    for label,var in (("ht_load","ht"),("ht_destroy","table"),("ht_expand","table"),("ht_purge","table")):
        head,tail=s.split("\n"+label+" (")
        signature,rest=tail.split("\n{\n",1)
        retire="false" if label=="ht_expand" else "true"
        s=head+"\n"+label+" ("+signature+"\n{\n  igcc_id_reset ("+var+", "+retire+");\n"+rest
    start="  table->searches++;"
    s=once(s,start,start+"""
  igcc_id_probe recent (table, str, len, hash);
  if (hashnode ready = recent.cached ())
    return ready;""")
    prefix,loop=s.split(start)
    head,tail=loop.split("  if (insert == HT_NO_INSERT)")
    if head.count("return node;")!=2:
        raise ValueError("unexpected probe count")
    head=head.replace("return node;","return recent.found (node);")
    return (prefix+start+head+"  recent.absent ();\n  if (insert == HT_NO_INSERT)"+tail).encode()


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("source",type=Path)
    cli.add_argument("out",type=Path)
    opts=cli.parse_args()
    data=generate((opts.source/"libcpp/symtab.cc").read_bytes())
    with opts.out.open("xb") as f:
        f.write(data)
