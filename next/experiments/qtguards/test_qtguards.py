#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase,main

from stage_qt import HERE,NEXT,stage,transform

sys.path[:0]=[str(NEXT/"launch"),str(NEXT/"debug/runtime")]
from route import Guarded
from routes import TOOLCHAIN,signature

HEADER=b"// banner\n#ifndef %s\n#define %s\n\n#include <QtCore/QObject>\n%s\n#endif\n"


def rows(root):
    src=root/"src"
    build=root/"b"
    build.mkdir()
    src.mkdir()
    entries=[]
    for n in ("first","second","third"):
        name=n+".cpp"
        path=src/name
        h=src/(n+"_p.h")
        guard=n.upper().encode()+b"_H"
        h.write_bytes(HEADER%(guard,guard,b"struct Test {};"))
        path.write_text('// banner\n#include "'+h.name+'"\nvoid f() {}\n')
        out="CMakeFiles/demo.dir/"+name+".o"
        entries.append(dict(directory=str(build),output=out,file=str(path),
                       arguments=[TOOLCHAIN,"-g","-std=c++20","-O0","-o",out,"-c",str(path)]))
    return entries,build


class Planning(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.rows,self.folder=rows(self.root)
        planner=transform((NEXT/"debug/runtime/planner.py").read_text())
        namespace={}
        exec(compile(planner,"private-planner","exec"),namespace)
        self.plan=namespace["select"]
        self.header=self.root/"src/first_p.h"

    def tasks(self,n=3):
        return self.plan(self.rows,self.folder,{},n)

    def test_positive(self):
        tasks=self.tasks()
        self.assertEqual(len(tasks),3)
        self.assertEqual(len({t.group for t in tasks.values()}),1)
        for k,t in tasks.items():
            self.assertIsInstance(t,Guarded)
            self.assertEqual(t.mode,"nested")
            self.assertEqual(t.read()[0],len(t.first))
            self.assertEqual(k,signature(str(t.folder),t.command,{}))
        self.assertEqual({t.mode for t in self.tasks(4).values()},{"single"})

    def test_changes(self):
        task=next(t for t in self.tasks().values() if t.path.stem=="first")
        before=self.header.read_bytes()
        self.header.write_bytes(before.replace(b"Test",b"Modified"))
        self.assertEqual(task.read()[0],len(task.first))
        for s in (before.replace(b"banner",b"longer"),before.replace(b"FIRST_H",b"NEW_H"),
                  before.replace(b"QObject",b"QFile"),b""):
            self.header.write_bytes(s)
            with self.assertRaises(ValueError):
                task.read()
        self.header.write_bytes(before)
        task.path.write_text('#include "other_p.h"\nint n;\n')
        with self.assertRaises(ValueError):
            task.read()

    def test_not_groupable(self):
        before=self.header.read_bytes()
        for s in (before.replace(b"banner",b"different"),before.replace(b"FIRST_H",b"OTHER_H",1),
                  before.replace(b"FIRST_H",b"BAD"),before.replace(b"/QObject",b"/../QObject"),
                  before.replace(b"QtCore",b"QtConcurrent"),before.replace(b"\n",b"\r\n"),
                  before.replace(b"#include",b"#pragma once\n#include")):
            self.header.write_bytes(s)
            self.assertEqual({t.mode for t in self.tasks().values()},{"single"})
        self.header.unlink()
        self.header.symlink_to("second_p.h")
        self.assertEqual({t.mode for t in self.tasks().values()},{"single"})

    def test_debug_and_flags(self):
        for flag in ("-g3","-g2","-DCLASS=42"):
            self.rows[0]["arguments"][1]=flag
            self.assertEqual({t.mode for t in self.tasks().values()},{"single"})
        self.rows[0]["arguments"][1]="-flto"
        self.assertEqual(len(self.tasks()),2)
        self.rows[0]["arguments"][1]="-g"
        self.rows.append(self.rows[0])
        self.assertEqual(len(self.tasks()),2)

    def test_temporary_runtime(self):
        out=self.root/"runtime"
        stage.stage(out)
        path=out/"planner.py"
        path.write_text(transform(path.read_text()))
        (out/"route.py").write_bytes((HERE/"route.py").read_bytes())
        subprocess.run([sys.executable,"-IB",out/"entry.py","edit","--help"],check=True,
                       capture_output=True,timeout=10)


if __name__=="__main__":
    main()
