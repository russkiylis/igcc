#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase,main
from unittest.mock import patch

from edit_subfolders import eligible,wrap

NEXT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(NEXT/"debug/runtime"),str(NEXT/"launch")]
import planner
from routes import TOOLCHAIN,signature


class Paths(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.path=".rcc/qmlcache/probe_pages/controls"

    def group(self,path,flag="-g"):
        out="CMakeFiles/probe.dir/"+path+"/"
        result=[]
        for n in ("A","B","C"):
            name=n+"_qml.cpp"
            obj=out+name+".o"
            src=str(self.root/path/name)
            result.append(dict(file=src,directory=str(self.root),output=obj,
                               arguments=[TOOLCHAIN,flag,"-O0","-o",obj,"-c",src]))
        return result

    def choose(self,rows):
        with patch.object(planner,"routes_for",wrap(planner.routes_for,planner.Task)):
            return planner.select(rows,self.root,{},3)

    def test_subtrees(self):
        direct=self.group("app/.rcc/qmlcache")
        new=self.group(self.path)+self.group("app/.rcc/qmlcache/team")
        self.assertFalse(planner.select(new,self.root,{},3))
        tasks=self.choose(new+direct)
        self.assertEqual(len(tasks),9)
        self.assertEqual(len({t.group for t in tasks.values()}),3)
        for key,t in tasks.items():
            self.assertEqual(t.mode,"qml")
            self.assertEqual(signature(str(self.root),t.command,{}),key)

    def test_unsupported(self):
        for name in ("nested/qmlcache/module","elsewhere",".rcc/other/nested","qmlcache/pages"):
            self.assertFalse(self.choose(self.group(name)))
        for flag in ("-g3","-flto","-include"):
            self.assertFalse(self.choose(self.group(self.path,flag)))
        self.assertFalse(self.choose(self.group(self.path)[:2]))
        rows=self.group(self.path)
        self.assertFalse(self.choose(rows+rows[:1]))
        rows[0]["arguments"][1]="-g1"
        self.assertFalse(self.choose(rows))
        self.assertFalse(eligible(self.root.parent/self.path/"Name_qml.cpp",self.root,()))
        self.assertFalse(eligible(self.root/self.path/"Name_js.cpp",self.root,()))

    def test_generated_later(self):
        task=next(iter(self.choose(self.group(self.path)).values()))
        src=task.path
        src.parent.mkdir(parents=True)
        with self.assertRaises(OSError):
            task.read()
        header=b"// /views/Box.qml\n#include <QtQml/qqmlprivate.h>\n"
        body=b"int a=4;\n"
        src.write_bytes(header+body)
        self.assertEqual(task.read(),(len(header),header+body))
        for raw in (b"// unknown\n"+header+body,header,header.replace(b"qmlprivate",b"other")+body):
            src.write_bytes(raw)
            with self.assertRaises(ValueError):
                task.read()
        src.unlink()
        target=self.root/"target"
        target.write_bytes(header+body)
        src.symlink_to(target)
        with self.assertRaises(ValueError):
            task.read()


if __name__=="__main__":
    main()
