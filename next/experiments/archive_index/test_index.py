#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise a new-file-only archive writer and rejection of unsupported inputs."""
from copy import deepcopy
import gzip
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main, skipUnless

import verify_index as v

LINUX=sys.platform.startswith("linux")
GNU=LINUX and shutil.which("ar") and shutil.which("ranlib")


def entries(raw):
    if raw[:8]!=b"!<arch>\n":
        raise ValueError("missing archive signature")
    k=8
    while k<len(raw):
        hdr=raw[k:k+60]
        if hdr[58:]!=b"\x60\n":
            raise ValueError("member header")
        size=int(hdr[48:58])
        data=raw[k+60:k+60+size]
        if len(data)!=size or size%2 and raw[k+60+size:k+61+size]!=b"\n":
            raise ValueError("truncated archive")
        yield k,hdr[:16].rstrip(),data
        k+=60+size+(size%2)


class Native(TestCase):
    @classmethod
    def setUpClass(cls):
        d=TemporaryDirectory()
        cls.addClassCleanup(d.cleanup)
        cls.exe=Path(d.name).resolve()/"igcc-archive"
        subprocess.run([os.environ.get("CXX","c++"),*v.b.FLAGS,v.b.CODE,"-o",cls.exe],check=True)

    def setUp(self):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home=Path(d.name).resolve()
        self.dest=self.home/"new.a"

    def invoke(self,objects,out=0,strict=True):
        cmd=[self.exe,*(["--native"] if strict else []),self.dest,*objects]
        p=subprocess.run(cmd,capture_output=True,cwd=self.home)
        self.assertEqual(p.returncode,out,p.stderr)
        return p.stderr

    def obj(self,name,source,*,cxx=False,extra=()):
        path=self.home/name
        path.parent.mkdir(parents=True,exist_ok=True)
        arch=[] if LINUX else ["--target=x86_64-linux-gnu"]
        tool="c++" if cxx else "cc"
        subprocess.run([tool,*arch,"-x","c++" if cxx else "c","-g","-c","-",*extra,"-o",path],
                       input=source.encode(),check=True)
        return path

    def compare(self,objects):
        if not GNU:
            return
        ref=self.home/"ordinary.a"
        subprocess.run(["ar","qc",ref,*objects],check=True)
        subprocess.run(["ranlib",ref],check=True)
        self.assertEqual(self.dest.read_bytes(),ref.read_bytes())

    def test_order(self):
        left=self.obj("left.o","extern int missing; int test(void){return missing;} int small;")
        right=self.obj("long_name_for_second_object.o","int value __attribute__((weak));")
        with left.open("ab") as f:
            f.write(b"x")
        inputs=[left,right]
        self.assertFalse(self.invoke(inputs))
        idx,ext,first,last=list(entries(self.dest.read_bytes()))
        self.assertEqual([a[1] for a in (idx,ext,first,last)],[b"/",b"//",b"left.o/",b"/0"])
        self.assertEqual(ext[2].rstrip(b"\n"),right.name.encode()+b"/")
        self.assertEqual((first[2],last[2]),(left.read_bytes(),right.read_bytes()))
        self.assertEqual(struct.unpack(">4I",idx[2][:16]),(3,first[0],first[0],last[0]))
        self.assertEqual(set(idx[2][16:].strip(b"\0").split(b"\0")),{b"test",b"small",b"value"})
        self.compare(inputs)

    def test_names_and_cpp(self):
        one=self.obj("a/shared.o","int first;")
        two=self.obj("b/shared.o","int second;")
        three=self.obj("1234567890123.o","int hidden __attribute__((visibility(\"hidden\")));")
        four=self.obj("12345678901234.o","int common;",extra=("-fcommon",))
        five=self.obj("instantiated template.o","template<int N> int f(){static int v=N;return v;}"
                      "int run(){return f<1>();}",cxx=True)
        inputs=[one,two,three,four,five]
        self.invoke(inputs)
        self.compare(inputs)
        if LINUX:
            src=self.home/"app.cc"
            src.write_text("int run(); int main(){return run()!=1;}\n")
            exe=self.home/"test"
            subprocess.run(["c++",src,self.dest,"-o",exe],check=True)
            subprocess.run([exe],check=True)

    @skipUnless(not LINUX and shutil.which("clang"),"cross-ELF check on a host with Clang")
    def test_cross_objects(self):
        objects=[]
        for cpu in ("aarch64","x86_64"):
            path=self.home/(cpu+".o")
            subprocess.run(["clang","--target="+cpu+"-linux-gnu","-x","c","-c","-","-o",path],
                           input=b"int add(int a, int b) { return a+b; }\n",check=True)
            self.invoke([path])
            index,item=list(entries(self.dest.read_bytes()))
            self.assertEqual(index[2][8:].rstrip(b"\0"),b"add")
            self.assertEqual(item[2],path.read_bytes())
            self.dest.unlink()
            objects.append(path)
        self.invoke(objects,out=125)
        self.assertFalse(self.dest.exists())

    def test_special_definitions(self):
        entries_=[]
        for n,code in enumerate((
                'static int local; int one(void) { return ++local; }',
                'extern int alias(void) __attribute__((alias("two"))); int two(void){return 2;}',
                'int __thread number; int *get_number(void){return &number;}',
                'int bss[8100]; int protected_var __attribute__((visibility("protected")));',
                'int __attribute__((weak)) weak_fn(void){return 7;}')):
            entries_.append(self.obj("part-"+str(n)+".o",code,extra=("-fPIC",)))
        self.invoke(entries_)
        data=list(entries(self.dest.read_bytes()))
        index=data[0][2]
        count,=struct.unpack(">I",index[:4])
        self.assertEqual(count,8)
        names=index[4+count*4:].rstrip(b"\0").split(b"\0")
        self.assertEqual(set(names),{b"one",b"alias",b"two",b"number",b"get_number",
                                     b"bss",b"protected_var",b"weak_fn"})
        self.compare(entries_)

    def test_names_at_exact_byte_boundaries(self):
        obj=self.obj("prototype.o","int exported;")
        names=("a b.o"," файл.o","x"*13+".o","x"*14+".o","é"*7+".o",
               "first/implementation.cpp.o","other/implementation.cpp.o","q"*253+".o")
        paths=[self.home/name for name in names]
        for path in paths:
            path.parent.mkdir(exist_ok=True)
            shutil.copyfile(obj,path)
        self.invoke(paths)
        rows=list(entries(self.dest.read_bytes()))
        self.assertEqual(len(rows),len(paths)+2)
        self.assertTrue(all(item[2]==obj.read_bytes() for item in rows[2:]))
        self.compare(paths)

    def test_reject_before_creation(self):
        original=self.obj("private.o","static int internal;")
        self.invoke([original],125)
        public=self.obj("public.o","int exported;")
        link=self.home/"link.o"
        link.symlink_to(public)
        newline=self.home/"line\nbreak.o"
        shutil.copyfile(public,newline)
        for candidate in ([link],[newline],[self.home],["missing.o"]):
            with self.subTest(candidate=candidate):
                self.invoke(candidate,125)
                self.assertFalse(self.dest.exists())
        self.invoke([original,public])
        self.compare([original,public])

    def test_bounds(self):
        file=self.obj("bounded.o","int exported; int fun(void){return exported;}")
        original=file.read_bytes()
        cases=[(4,b"\1"),(5,b"\2"),(16,b"\2"),(18,b"\0\0"),(40,b"\xff"*8),
               (52,b"\0\0"),(58,b"\x08"),(60,b"\xff\xff"),(62,b"\0\0")]
        for k,repl in cases:
            with self.subTest(offset=k):
                file.write_bytes(original[:k]+repl+original[k+len(repl):])
                self.invoke([file],out=125)
                self.assertFalse(self.dest.exists())

    def test_multiple_writes(self):
        obj=self.obj("x.o","long value;")
        items=[obj]*135
        self.invoke(items)
        self.assertEqual(len(list(entries(self.dest.read_bytes()))),136)
        self.compare(items)

    def test_new_archive_only(self):
        obj=self.obj("x.o","int variable;")
        self.dest.write_bytes(b"keep")
        self.invoke([obj],1,False)
        self.assertEqual(self.dest.read_bytes(),b"keep")
        self.dest.unlink()
        self.dest.symlink_to(obj)
        self.invoke([obj],1)
        self.assertTrue(self.dest.is_symlink())

    def test_no_partial_output(self):
        first=self.obj("one.o","int first;")
        second=self.home/"other.o"
        for raw in (b"",b"not ELF"*30,first.read_bytes()[:90]):
            second.write_bytes(raw)
            self.invoke([first,second],125)
            self.assertFalse(self.dest.exists())
        self.invoke(["@file"],2,False)
        self.assertFalse(self.dest.exists())

    @skipUnless(GNU,"GNU ar integration")
    def test_fallback(self):
        obj=self.obj("first.o","int first;")
        obj.chmod(0o755)
        self.invoke([obj],125)
        self.assertIn(b"using GNU ar",self.invoke([obj],strict=False))
        self.compare([obj])

    @skipUnless(GNU and shutil.which("gcc"),"GCC LTO object")
    def test_plugin(self):
        path=self.home/"opt.o"
        subprocess.run(["gcc","-flto","-c","-o",path,"-x","c","-"],input=b"int public_var;",check=True)
        self.invoke([path],125)
        self.assertFalse(self.dest.exists())


class Evidence(TestCase):
    def test_writer(self):
        base=json.load(gzip.open(v.RESULTS/"full.json.gz"))
        ref=v.reference()
        v.check(base,"full",ref)
        for k,wrong in (("side","llvm"),("ns",0),("sha","0"*64),("size",1)):
            data=deepcopy(base)
            data["runs"][0][k]=wrong
            with self.assertRaises(ValueError):
                v.check(data,"full",ref)


if __name__=="__main__":
    main()
