#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import random
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase,main

from prepare import HERE,part,update
import survey

MOCK=r"""
#include <cassert>
#include <cctype>
#include <cstring>
#include <cstdio>
#include <string>
using uchar=unsigned char;
#define ISALNUM std::isalnum
enum { NT_VOID, NT_USER_MACRO, T_IFNDEF };
struct cpp_macro { int count,fun_like,syshdr; };
struct cpp_hashnode {
  int type,flags,deferred,is_directive;
  struct {cpp_macro *macro;} value;
};
void _cpp_free_definition(cpp_hashnode *p) {p->type=NT_VOID; p->value.macro=nullptr;}
struct if_stack {
  if_stack *next;
  bool was_skipping,skip_elses;
  int type;
  const cpp_hashnode *mi_cmacro,*mi_def_cmacro;
};
struct cpp_buffer {struct if_stack *if_stack;};
struct cpp_reader {
  cpp_buffer *buffer;
  struct { bool skipping; } state;
  const cpp_hashnode *mi_cmacro,*mi_ind_cmacro,*mi_def_cmacro;
};
using hashnode=cpp_hashnode*;
"""
TESTS=r"""
static const uchar *bytes_view(const std::string &s) {
  return reinterpret_cast<const uchar *>(s.data());
}
static std::string text(const std::string &key, std::string include="<QtCore/QObject>") {
  return "// A\n#ifndef "+key+"\n#define "+key+"\n\n#include "+include+"\nint object;\n#endif\n";
}
int main(){
  igcc_guard_layout a{},b{};
  std::string one=text("A_H"),two=text("LONG_ENTRY_P_H");
  assert(a.parse(bytes_view(one),one.size()));
  assert(b.parse(bytes_view(two),two.size()));
  assert(a.same(bytes_view(one),b,bytes_view(two)));
  assert(a.end==one.find("int object") && b.end==two.find("int object"));
  for(size_t i=0;i<=a.end;i++) {
    igcc_guard_layout short_header{};
    assert(!short_header.parse(bytes_view(one),i));
  }
  for(auto s:{text("A_H","\"B.h\""),text("A_H","<QtCore/qobject.h>"),"\n"+two}) {
    assert(b.parse(bytes_view(s),s.size()));
    assert(!a.same(bytes_view(one),b,bytes_view(s)));
  }
  auto different=two;
  different[different.rfind("LONG_ENTRY_P_H")]='Q';
  for(auto s:{text("bad_H"),text("A"),text("X_H","\"\""),text("A_H","<>"),text("A_H","<a//b>"),
              text("A_H","\"../x.h\""),text("A_H","HEADER"),text("A_H","<a\""),
              text(std::string(62,'A')+"_H"),"/*banner*/\n"+two,"// b?" "\n"+two,
              "// slash\\\n"+two,std::string(8192,'\n')+two,different}) {
    assert(!b.parse(bytes_view(s),s.size()));
  }
  cpp_macro definition{};
  cpp_hashnode old{},fresh{};
  old.value.macro=&definition;
  old.type=NT_USER_MACRO;
  struct if_stack frame{nullptr,false,true,T_IFNDEF,&old,nullptr};
  cpp_buffer buffer{&frame};
  cpp_reader reader{};
  reader.buffer=&buffer;
  assert(igcc_guard_frame(&reader,&old,nullptr));
  frame.next=&frame;
  assert(!igcc_guard_frame(&reader,&old,&fresh));
  frame.next=nullptr;
  old.flags=32;
  assert(!igcc_guard_frame(&reader,&old,&fresh));
  old.flags=0;
  fresh.type=NT_USER_MACRO;
  assert(!igcc_guard_frame(&reader,&old,&fresh));
  fresh.type=NT_VOID;
  assert(igcc_guard_frame(&reader,&old,&fresh));
  assert(old.type==NT_VOID && !old.value.macro && frame.mi_cmacro==&fresh);
  assert(fresh.type==NT_USER_MACRO && fresh.value.macro==&definition);
  igcc_guard_observe(&old);
  assert(igcc_guard_return(&fresh)==&fresh && igcc_guard_unchanged(&old));
  assert(igcc_guard_return(&old)==&old && !igcc_guard_unchanged(&old));
  igcc_guard_observe(nullptr);
  assert(!igcc_guard_unchanged(&old));
  unsigned char word[2];
  while (fread(word,1,2,stdin)==2) {
    size_t size=word[0]*256+word[1];
    std::string bytes(size,'\0');
    assert(fread(bytes.data(),1,size,stdin)==size);
    igcc_guard_layout g{};
    bool match=g.parse(bytes_view(bytes),size);
    printf("%zu\n",match ? g.end : size_t(0));
  }
}
"""


def variations():
    rng=random.Random(941017)
    target=b"// private\n#ifndef SOME_FILE_P_H\n#define SOME_FILE_P_H\n\n#include <QtCore/qglobal.h>\n;"
    for i in range(len(target)+1):
        yield target[:i]
    for i in (8190,8191,8192,8193):
        yield b"\n"*(i+1-len(target))+target
    for name in (b"A_H",b"A"*61+b"_H",b"A"*62+b"_H",b"Qt_H",b"_H"):
        yield target.replace(b"SOME_FILE_P_H",name)
    for header in (b'"a"',b"<a>",b"<.a>",b'"../a"',b'"a+1.h"',b"<a//b>"):
        yield target.replace(b"<QtCore/qglobal.h>",header)
    for _ in range(4096):
        p=bytearray(target)
        p[rng.randrange(len(p))]=rng.randrange(256)
        yield bytes(p)


def grammar():
    data=bytearray()
    expected=[]
    for v in variations():
        info=survey.sample(Path("test.cpp"),b'#include "test_p.h"\n;',{"test_p.h":v})
        data.extend(len(v).to_bytes(2,"big")+v)
        expected.append(info[-1] if len(info)==6 else 0)
    return data,expected


class Layout(TestCase):
    def test_cpp(self):
        src=(HERE.parent/"nested/cut.inc").read_text()
        lead=src[src.index("static size_t\nigcc_skip_banners"):src.index("static bool\nigcc_inner")]
        with TemporaryDirectory() as d:
            file=Path(d)/"guards.cc"
            file.write_text(MOCK+lead+part("guards")+part("symbols")+part("conditional")+TESTS)
            exe=Path(d)/"guards"
            subprocess.run(["c++","-std=c++17","-O2","-Wall","-Wextra","-Werror",file,"-o",exe],check=True)
            data,expected=grammar()
            result=subprocess.check_output([exe],input=data,timeout=6)
            actual=list(map(int,result.splitlines()))
            self.assertEqual(actual,expected)

    def test_wrong_unit(self):
        for text in ("", "aaa"):
            with self.assertRaises(ValueError):
                update(text,"a","b")


if __name__=="__main__":
    main()
