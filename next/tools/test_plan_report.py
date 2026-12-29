#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase,main
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import plan_report as view


class Plan(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.build=self.root/"build"
        self.build.mkdir()
        self.db=self.build/"compile_commands.json"
        self.rows=[]
        (self.build/"build.ninja").touch()
        (self.build/"CMakeCache.txt").write_text(
            "CMAKE_CXX_COMPILER_LAUNCHER:UNINITIALIZED=/usr/bin/igcc-lab-launch\n")

    def add(self,name,body='#include "core.h"\nint object;\n',*,tool="/usr/bin/ig++",folder=None,
            flags=("-g","-O0","-DSECRET_VALUE=123456"),target="sample"):
        src=(folder or self.root)/name
        obj="CMakeFiles/"+target+".dir/"+name+".o"
        if body is not None:
            src.write_text(body)
        row=dict(directory=str(self.build),file=str(src),output=obj,
                 arguments=[tool,*flags,"-o",obj,"-c",str(src)])
        self.rows.append(row)
        return row

    def analyze(self,env=None,limit=3,simulate=False):
        self.db.write_text(json.dumps(self.rows))
        before=self.db.read_bytes()
        with patch("subprocess.Popen",side_effect=AssertionError("unexpected process")):
            out=view.inspect(self.build,env or {},limit,simulate)
        self.assertEqual(before,self.db.read_bytes())
        self.assertEqual(len(self.rows),out["shared"]+out["single_prefix"]+sum(out["skipped"].values()))
        for data in (view.render(out),view.render(out,True),json.dumps(out)):
            for s in ("SECRET_VALUE",str(self.root),"random-name","CUSTOM_PATH"):
                self.assertNotIn(s,data)
        return out

    def test_grouped_and_single(self):
        for k in "abc":
            self.add(k+".cpp")
        for k in "def":
            self.add(k+".cpp",f'#include "{k}.h"\nint n;\n')
            (self.root/(k+".h")).write_text('#pragma once\n#include "thing.h"\nstruct T {};\n')
        self.add("random-name.cpp","#include <string>\nint n;\n")
        self.add("bare.cpp","int f();\n")
        self.add("missing.cpp",None)
        data=self.analyze()
        self.assertEqual(data["modes"],dict(literal=3,nested=3,single=3,qml=0))
        self.assertEqual((data["groups"],data["candidates"],data["single_prefix"]),(2,9,1))
        self.assertEqual(data["skipped"],{"missing_prefix":1,"unreadable":1})
        self.assertEqual(data["launcher"],"expected")
        self.assertEqual(self.analyze(limit=4)["shared"],0)

    def test_generated(self):
        folder=self.build/"qmlcache"
        folder.mkdir()
        for k in "abc":
            self.add(k+"_qml.cpp",None,folder=folder)
        self.add("generated.cpp",None,folder=self.build)
        data=self.analyze()
        self.assertEqual(data["modes"]["qml"],3)
        self.assertEqual(data["skipped"],{"group":1})

    def test_diagnose(self):
        for flags,name in ((("-flto=auto",),"lto"),(("-include","a.h"),"pch"),
                           (("-gsplit-dwarf",),"debug"),(("-fother",),"flags")):
            self.add(name+".cpp",flags=flags)
        self.add("same.cpp")
        self.add("same.cpp",target="other")
        self.add("other.c")
        self.add("bad.cpp")["directory"]="unrelated"
        self.add("tool.cpp",tool="/usr/bin/clang++")
        self.add("test.cpp")["output"]="../test.o"
        self.rows.append(None)
        self.assertEqual(self.analyze()["skipped"],dict(
            path=1,compiler=1,directory=1,duplicate=2,source=1,flags=1,debug=1,pch=1,lto=1,row=1))

    def test_simulation(self):
        for k,driver in zip("abc",("/usr/bin/c++","/usr/bin/g++","g++-16")):
            row=self.add(k+".cpp",tool=driver)
            if k=="b":
                import shlex
                row["command"]=shlex.join(row.pop("arguments"))
        self.add("untouched.cpp",tool="/opt/CUSTOM_PATH/g++")
        before=self.analyze()
        self.assertEqual(before["candidates"],0)
        after=self.analyze(simulate=True)
        self.assertEqual((after["shared"],after["changed"]),(3,3))
        self.assertEqual(after["skipped"],{"compiler":1})

    def test_blockers(self):
        self.add("file.cpp")
        for name in ["IGCC_GCC","IGCC_PIPE","IGCC_LAB_SESSION","LD_PRELOAD"]:
            data=self.analyze({name:"CUSTOM_PATH"})
            self.assertEqual(data["blocked"],[name])
            self.assertEqual(data["skipped"],{"off":1})
        self.assertFalse(self.analyze({"IGCC_CACHE":"0","IGCC_GCC":"16"})["blocked"])

    def test_command_is_data(self):
        target=self.root/"CUSTOM_PATH"
        row=self.add("safe.cpp")
        row["command"]="touch "+str(target)+" && "+" ".join(row.pop("arguments"))
        self.assertEqual(self.analyze()["skipped"],{"compiler":1})
        self.assertFalse(target.exists())
        (self.build/"CMakeCache.txt").write_text("CMAKE_CXX_COMPILER_LAUNCHER:STRING=CUSTOM_PATH\n")
        self.assertEqual(self.analyze()["launcher"],"custom")

    def test_symlinks_and_errors(self):
        self.add("src.cpp",None)
        (self.root/"src.cpp").symlink_to(self.build/"CMakeCache.txt")
        self.assertEqual(self.analyze()["skipped"],{"unreadable":1})
        self.db.unlink()
        self.db.symlink_to(self.build/"CMakeCache.txt")
        with self.assertRaises(ValueError):
            view.inspect(self.build,{})
        self.db.unlink()
        for s in ("{}", "invalid CUSTOM_PATH", "[[[["):
            self.db.write_text(s)
            text=StringIO()
            with redirect_stdout(text),redirect_stderr(text):
                self.assertEqual(view.main([str(self.build),"--lang","ru"]),2)
            self.assertNotIn(str(self.build),text.getvalue())
            self.assertNotIn("CUSTOM_PATH",text.getvalue())

    def test_cli(self):
        self.add("single.cpp")
        expected=self.analyze()
        text=StringIO()
        with redirect_stdout(text),patch.dict(os.environ,{},clear=True):
            self.assertEqual(view.main([str(self.build),"--json"]),0)
        self.assertEqual(json.loads(text.getvalue()),expected)


if __name__=="__main__":
    main()
