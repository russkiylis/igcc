#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase,main
import compose
from ranges import POISON,predict,regions,spans

HEADER=r"""
#include <cassert>
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <cerrno>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>
bool skipped=false,allow_continue=true,replay=true,data=true;
unsigned index_=17;
FILE *asm_out_file,*events;
struct Location { const char *file; int line; };
struct Function { int function_end_locus; };
static Function body{10};
Function *cfun=&body;
const char *main_input_filename="sample.cpp";
int current_function_decl=5;
#define DECL_SOURCE_LOCATION(x) (x)
Location expand_location(int n) {return Location{"sample.cpp",n};}
void check(bool ok,const char *s) {if (!ok) {fprintf(stderr,"test failure: %s\n",s);_Exit(35);}}
bool consistent(bool ok,const char *s) {assert(!strcmp(s,"rolled back"));return ok;}
"""
MAIN=r"""
int main(int argc,char **argv) {
  assert(argc==3);
  asm_out_file=fopen(argv[1],"w+x");
  events=tmpfile();
  assert(asm_out_file && events);
  fputs("before",asm_out_file);
  span();
  if (checkpoint()) {
    fputs("child",asm_out_file);
    fflush(asm_out_file);
    if(!strcmp(argv[2],"complete")) _Exit(0);
    if(!strcmp(argv[2],"unexpected")) _Exit(9);
    if(!strcmp(argv[2],"wrong")) {
      fputs("other refusal\n",stderr);
      _Exit(125);
    }
    fputs("igcc experiment refused at 30: more than one GIMPLE difference\n",stderr);
    _Exit(125);
  }
  assert(!strcmp(argv[2],"refuse"));
  assert(ftell(asm_out_file)==6);
  fputs("parent",asm_out_file);
  assert(!fclose(asm_out_file));
  rewind(events);
  char buf[128]={};
  assert(fread(buf,1,127,events)>0);
  assert(!strcmp(buf,"span 17 5 10\nrollback 17 30 6\n"));
  fclose(events);
}
"""


def body(name,op):
    return b"\t.type\t"+name+b", @function\n"+name+b":\n\t"+op+b"\n\t.size\t"+name+b", .-"+name+b"\n"


class Checkpoint(TestCase):
    def test_file(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            src=root/"probe.cc"
            src.write_text(HEADER+(compose.HERE/"checkpoint.inc").read_text()+MAIN)
            exe=root/"probe"
            subprocess.run(["c++","-std=c++17","-Wall","-Wextra","-Werror",src,"-o",exe],check=True)
            for test,rc,want in (("complete",0,b"beforechild"),("refuse",0,b"beforeparent"),
                                 ("unexpected",35,None),("wrong",35,None)):
                output=root/(test+".s")
                p=subprocess.run([exe,output,test],timeout=10,capture_output=True)
                self.assertEqual(p.returncode,rc,p.stderr)
                if want is not None:
                    self.assertFalse(p.stderr)
                    self.assertEqual(output.read_bytes(),want)
                else:
                    self.assertIn(b"test failure",p.stderr)

    def test_spans(self):
        known=spans(["span 3 1 2","span 7 2 3"],8,4)
        self.assertEqual(predict(known,b"a\nb\nc\n",b"x\ny\nc\n"),(7,{1:[3],2:[3,7]}))
        for after in (b"a\nb\nc\nd\n",b"a\nb\nc\n",b"a\nb\nc\ne\n"):
            with self.assertRaises(ValueError):
                predict(known,b"a\nb\nc\n",after)
        with self.assertRaises(ValueError):
            predict(known,b"a\nb\nc\nd\n",b"a\nb\nc\ne\n")
        for rows in ([],["span 5 2 1"],["span 2 3 4","span 1 1 1"],["span 1 0 3"]):
            with self.assertRaises(ValueError):
                spans(rows,10,8)

    def test_ranges(self):
        old,new=body(b"a",b"ret"),body(b"a",b"nop")
        next_old,next_new=body(b"b",b"ret"),body(b"b",b"nop\n\tnop")
        first=old+b"abc"+next_old
        second=new+b"abc"+next_new+POISON
        events=[(1,0,len(old),0,len(new)),(4,len(old)+3,len(first),len(new)+3,len(second)-len(POISON))]
        self.assertEqual(len(regions(first,second,events,5,10)),2)
        for s in (second.replace(b"abc",b"xyz"),second.replace(new,old),
                  second.replace(POISON,b""),second+POISON,second.replace(b"b,",b"c,")):
            with self.assertRaises(ValueError):
                regions(first,s,events,5,10)
        for bad in (events[::-1],[],events+events):
            with self.assertRaises(ValueError):
                regions(first,second,bad,5,10)
        with self.assertRaises(ValueError):
            regions(first,second,events,4,10)

    def test_source(self):
        self.assertEqual(compose.source().count(b"pid_t pid = fork();"),1)
        with self.assertRaises(ValueError):
            compose.generate(b"unknown plugin")


if __name__=="__main__":
    main()
