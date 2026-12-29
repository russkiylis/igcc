#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate one instrumented tree.cc without changing GCC's tree structures or its sources."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

HERE=Path(__file__).resolve().parent
PIN="275abbcfa647cc6c122b11aaf03582a674e499452ad56a5b574d1808c8bc9c6d"


def generate(data):
    if sha256(data).hexdigest()!=PIN:
        raise ValueError("expected GCC 16.2.0 tree.cc")
    s=data.decode()
    anchor="/* Returns true if T is, contains, or refers to a type with variable"
    pre,rest=s.split(anchor)
    begin="      /* This is variably modified if some field's type is.  */"
    body,rest=rest.split(begin)
    loop="      for (t = TYPE_FIELDS (type); t; t = DECL_CHAIN (t))\n"
    if not rest.startswith("\n"+loop):
        raise ValueError("unexpected loop")
    original,end=rest[len(loop)+1:].split("      break;\n\n    case ARRAY_TYPE:",1)
    if original.count("return true;")!=1 or "QUAL_UNION_TYPE" not in original:
        raise ValueError("unexpected field checks")
    return (pre+(HERE/"index.inc").read_text()+"\n"+anchor+body+begin+"""
      if (!igcc_fields_policy.slots)
        {
"""+ "".join("    "+x.expandtabs(8) if x.strip() else x for x in (loop+original).splitlines(True))+"""
          break;
        }
      {
        igcc_class_lookup recent;
        if (recent.lookup (type, fn))
          break;
        for (t = TYPE_FIELDS (type); t; t = DECL_CHAIN (t))
          {
            recent.visit (t);
"""+ "".join("    "+x.expandtabs(8) if x.strip() else x for x in original.splitlines(True))+"""
          }
        recent.finish ();
      }
      break;

    case ARRAY_TYPE:"""+end).encode()


if __name__=="__main__":
    ap=ArgumentParser(description=__doc__)
    ap.add_argument("input",type=Path)
    ap.add_argument("output",type=Path)
    a=ap.parse_args()
    unit=generate(a.input.read_bytes())
    with a.output.open("xb") as out:
        out.write(unit)
