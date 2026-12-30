#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the packaged command entry points, preflight and report compatibility."""
import gzip
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase,main

import assemble_lab as a

class Lab(TestCase):
    @classmethod
    def setUpClass(cls):
        tmp=TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root=Path(tmp.name).resolve()
        cls.bin=cls.root/"bin"
        cls.lib=cls.root/"lib/igcc-lab"
        cls.lib.parent.mkdir()
        a.stage(cls.lib,cls.bin)
        sys.path.insert(0,str(cls.lib))
        cls.addClassCleanup(sys.path.remove,str(cls.lib))
        import editor,planner,routes,session
        cls.editor=editor
        cls.planner=planner
        cls.routes=routes
        cls.session=session

    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name).resolve()/"build"
        self.folder.mkdir()

    def cli(self,program,*args,status=0):
        p=subprocess.run([sys.executable,"-IB",program,*args],capture_output=True,timeout=15)
        self.assertEqual(p.returncode,status,(p.stdout[-300:],p.stderr[-300:]))
        return p.stdout

    def group(self,name="Value"):
        rows=[]
        for stem in ("a","long_component","z"):
            source=self.folder.parent/(stem+".cpp")
            src=source.with_suffix(".h")
            src.write_text("#pragma once\n#include <"+name+">\nint value;\n")
            source.write_text('#include "'+src.name+'"\nvoid test() {}\n')
            target="CMakeFiles/demo.dir/"+source.name+".o"
            rows.append(dict(file=str(source),output=target,directory=str(self.folder),
                             arguments=[self.routes.TOOLCHAIN,"-g","-O0","-o",target,"-c",str(source)]))
        return rows

    def test_explicit(self):
        self.assertEqual(self.session.VERSION,a.VERSION)
        entry=self.lib/"entry.py"
        self.assertEqual(self.cli(entry,"--version").strip(),("igcc-lab "+a.VERSION).encode())
        for arg in ("--extra-parsers","--angles","--trim"):
            self.assertIn(arg.encode(),self.cli(entry,"edit","--help"))
            self.assertNotIn(arg.encode(),self.cli(entry,"build","--help"))
        for arg in ("-1","+9","2.5"):
            self.cli(entry,"edit",self.folder,"--extra-parsers",arg,status=2)

    def test_capture(self):
        for guards in (True,False):
            for name in ("QMetaType","QtCore/qstring.h","Root/Path/v-2.h","../A","Bad//Name","ab..c"):
                rows=self.group(name)
                for active in (False,True,False):
                    choices=self.planner.select(rows,self.folder,{},3,guards=guards,angles=active)
                    mode="nested" if active and ".." not in name and "//" not in name else "single"
                    self.assertEqual([c.mode for c in choices.values()],[mode]*3)
                    if mode=="nested":
                        for c in choices.values():
                            c.read()
                        Path(rows[0]["file"]).with_suffix(".h").write_text("#pragma once\n#include <Other>\n")
                        with self.assertRaises(ValueError):
                            next(c for c in choices.values() if c.path==Path(rows[0]["file"])).read()
                        self.group(name)

    def test_mixed_names(self):
        rows=self.group()
        Path(rows[0]["file"]).with_suffix(".h").write_text("#pragma once\n#include <Other>\nint value;\n")
        found=self.planner.select(rows,self.folder,{},3,angles=True)
        self.assertEqual([v.mode for v in found.values()],["single"]*3)
        found=self.planner.select(rows,self.folder,{},2,angles=True)
        self.assertEqual(sum(v.mode=="nested" for v in found.values()),2)

    def test_preflight(self):
        (self.folder/"compile_commands.json").write_text(json.dumps(self.group()))
        for extra in ([],["--angles"],["--angles","--guards"]):
            out=json.loads(self.cli(self.bin/"igcc-lab-plan",self.folder,"--json",*extra))
            self.assertEqual(out["version"],a.VERSION)
            self.assertIs(out["angles"],bool(extra))
            self.assertEqual(out["format"],3)

    def test_slots(self):
        from types import SimpleNamespace
        import retained,extra
        for count in (0,2,8):
            engine=SimpleNamespace(Lane=self.editor.Lane,Slots=extra.extend(self.editor,count),Index=self.editor.Index)
            cls,_=retained.extension(engine,self.folder/"choice.cpp")
            root=self.folder/str(count)
            root.mkdir()
            pool=cls(root,2,self.lib,overlap=True)
            try:
                for expected in (2,2+count,2+count):
                    pool.begin()
                    self.assertEqual(len(pool.all),expected)
                    self.assertEqual(pool.remaining,2)
                    self.assertNotIn(pool.saved,pool.all)
            finally:
                pool.close()

    def test_report(self):
        results=a.EXP/"angle/results/first.json.gz"
        if not results.exists():
            self.skipTest("timing fixture in git only")
        report=json.load(gzip.open(results))["runs"][1]["report"]
        path=self.folder/"report.json"
        cmd=self.bin/"igcc-lab-report"
        path.write_text(json.dumps(report))
        old=json.loads(self.cli(cmd,path,"--json"))
        self.assertEqual(old["version"],a.BASE.VERSION)
        report.update(trim=False,angles=True,extra_parsers=3,version=a.VERSION)
        path.write_text(json.dumps(report))
        new=json.loads(self.cli(cmd,path,"--json"))
        self.assertEqual(new,dict(old,trim=False,angles=True,extra_parsers=3,version=a.VERSION))
        self.assertIn(b"--extra-parsers 3",self.cli(cmd,path,"--details","--lang","ru"))
        report["trim"]=True
        path.write_text(json.dumps(report))
        self.cli(cmd,path,status=2)
        for step in report["steps"]:
            step["trimmed"]=0
        report["steps"][0]["trimmed"]=1
        path.write_text(json.dumps(report))
        self.assertEqual(json.loads(self.cli(cmd,path,"--json"))["trimmed"],1)
        for key,v in (("extra_parsers",9),("extra_parsers",True),("angles",1)):
            path.write_text(json.dumps(dict(report,**{key:v})))
            self.cli(cmd,path,status=2)


if __name__=="__main__":
    main()
