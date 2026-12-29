#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise all planning modes in one privately staged copy of the proposed runtime."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase,main

import assemble
import merge
import plan_tool


class Plan(TestCase):
    @classmethod
    def setUpClass(cls):
        temp=TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.image=Path(temp.name).resolve()/"lib"
        assemble.render(cls.image)
        sys.path.insert(0,str(cls.image))
        import planner,gate,routes
        cls.addClassCleanup(sys.path.remove,str(cls.image))
        cls.planner=planner
        cls.gate=gate
        cls.routes=routes

    def setUp(self):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.folder=Path(d.name).resolve()/"build"
        self.folder.mkdir()

    def group(self,kind,suffix=".h",flag="-g"):
        out=[]
        base=self.folder.parent/kind
        generated=kind=="generated"
        if generated:
            base=self.folder/".rcc/qmlcache/ui/team"
        else:
            base.mkdir(exist_ok=True)
        for i,key in enumerate(("big","long_component","c")):
            stem=key+"_qml" if generated else key
            src=base/(stem+".cpp")
            header=base/(key+suffix)
            mark="// Copyright (C) "+("X"*(i+1))+"\n" if kind=="guards" else ""
            if kind=="guards":
                guard=key.upper()+"_H"
                header.write_text(mark+f'#ifndef {guard}\n#define {guard}\n\n#include "common.h"\nint i;\n#endif\n')
            elif kind=="once":
                header.write_text('#pragma once\n#include "common.h"\nint i;\n')
            if not generated:
                first=header.name if kind!="literal" else "common.h"
                src.write_text(mark+f'#include "{first}"\nvoid {key}() {{}}\n')
            output="CMakeFiles/demo.dir/"+kind+"/"+src.name+".o"
            out.append(dict(file=str(src),directory=str(self.folder),output=output,
                            arguments=[self.routes.TOOLCHAIN,flag,"-O0","-o",output,"-c",str(src)]))
        return out

    def tasks(self,rows,on):
        result=self.planner.select(rows,self.folder,{},3,guards=on)
        for k,t in result.items():
            self.assertEqual(k,self.routes.signature(str(self.folder),t.command,{}))
        return list(result.values())

    def test_joint(self):
        guards=self.group("guards","_p.h")
        others=self.group("once")+self.group("literal")+self.group("generated")
        for on in (False,True):
            selected=self.tasks(guards+others,on)
            self.assertEqual(len(selected),12)
            special=[t for t in selected if isinstance(t,self.gate.Guarded)]
            self.assertEqual(len(special),3*on)
            self.assertEqual(len({t.group for t in special}),int(on))
            self.assertEqual(sorted(t.mode for t in selected),sorted(["nested","literal","qml",
                             "nested" if on else "single"]*3))
            self.assertTrue(all(t.read()[0]>0 for t in special))

    def test_defensive(self):
        rows=self.group("guards")
        original=self.tasks(rows,True)
        entry=next(t for t in original if t.path.name=="big.cpp")
        sibling=entry.path.with_suffix(".h")
        data=sibling.read_bytes()
        for updated in (data.replace(b"BIG_H",b"CUSTOM_H"),data.replace(b"common",b"variant"),
                        data.replace(b"(C) X",b"(C) Y"),data.replace(b"#ifndef",b"#if")):
            sibling.write_bytes(updated)
            with self.assertRaises(ValueError):
                entry.read()
        sibling.write_bytes(data.replace(b"Copyright",b"copyright"))
        self.assertEqual({t.mode for t in self.tasks(rows,True)},{"single"})
        self.assertEqual({t.mode for t in self.tasks(self.group("guards",flag="-g3"),True)},{"single"})
        self.assertFalse(self.tasks(self.group("generated",flag="-g3"),True))

    def test_nested_without_second_boundary(self):
        import editor
        from unittest.mock import Mock,patch
        class Compiled(Exception):
            pass
        for i,kind in enumerate(("guards","once")):
            task=self.tasks(self.group(kind),True)[0]
            lane=editor.Lane(self.folder,i,self.image)
            lane.group=task.group
            parent=lane.parent=Mock(active=None,prefix_diagnostics=False)
            parent.sibling.side_effect=Compiled
            event={}
            with patch.object(editor,"output_paths"),patch.object(editor,"Job"):
                with self.assertRaises(Compiled):
                    lane.perform(task,False,True,event)
                parent.sibling.assert_called_once_with(task.path)
                parent.promote.assert_not_called()
                self.assertNotIn("promotion_ns",event)
                self.assertFalse(event["body"])
                # Once a later boundary exists, a refusal is final.
                cut,data=task.read()
                extra=b'#include "more.h"\n'
                task.path.write_bytes(data[:cut]+extra+data[cut:])
                parent.promote.return_value={"status":125,"ns":1}
                self.assertEqual(lane.perform(task,False,True,{}),"promotion refused")
                parent.promote.assert_called_once_with(task.path,cut+len(extra))
                self.assertEqual(parent.sibling.call_count,1)

    def test_runtime(self):
        def query(*args):
            return subprocess.check_output([sys.executable,"-IB",self.image/"entry.py",*args],timeout=10)
        self.assertIn(assemble.VERSION.encode(),query("--version"))
        for opt in (b"--guards",b"--keep",b"--overlap"):
            self.assertIn(opt,query("edit","--help"))
            self.assertNotIn(opt,query("build","--help"))
        with self.assertRaises(ValueError):
            assemble.render(self.image)
        for name,signature in assemble.hashes().items():
            self.assertEqual(merge.digest((self.image/name).read_bytes()),signature)
        self.assertIn("NESTED=2",(self.image/"guarded").read_text())
        self.assertIn("NESTED=1",(self.image/"nested").read_text())

    def test_report(self):
        rows=self.group("guards","_p.h")+self.group("generated")+self.group("literal")
        db=self.folder/"compile_commands.json"
        db.write_text(json.dumps(rows))
        root=self.folder.parent/"opt"
        (root/"bin").mkdir(parents=True)
        (root/"lib").mkdir()
        assemble.render(root/"lib/igcc-lab")
        tool=root/"bin/igcc-lab-plan"
        tool.write_bytes(plan_tool.source())
        keep=Path(rows[0]["file"])
        def report(*args,status=0,env=None):
            before={p:p.read_bytes() for p in root.parent.rglob("*") if p.is_file()}
            result=subprocess.run([sys.executable,"-IB",tool,self.folder,*args],
                                  env=env or {"LC_ALL":"C"},capture_output=True,timeout=20)
            self.assertEqual(result.returncode,status,result.stderr)
            self.assertEqual(before,{p:p.read_bytes() for p in root.parent.rglob("*") if p.is_file()})
            self.assertNotIn(str(root.parent).encode(),result.stdout+result.stderr)
            self.assertNotIn(b"long_component",result.stdout+result.stderr)
            self.assertNotIn(b"-O0",result.stdout+result.stderr)
            return result.stdout.decode()
        regular=json.loads(report("--json","--keep",keep))
        self.assertEqual((regular["shared"],regular["guarded"],regular["keep"]),(6,0,"eligible"))
        self.assertEqual(regular["version"],assemble.VERSION)
        opts=["--guards","--keep",keep]
        trial=json.loads(report("--json",*opts))
        self.assertEqual((trial["shared"],trial["guarded"],trial["keep"]),(9,3,"shared"))
        self.assertEqual(trial["modes"]["qml"],3)
        self.assertIn("общей группе",report("--lang","ru",*opts))
        self.assertIn("eligible file",report("--keep",keep))
        self.assertEqual(json.loads(report("--json",*opts,env={"IGCC_DISABLE":"1"}))["shared"],0)
        report("--keep",self.folder/"missing.cpp",status=2)
        for row in rows:
            row["arguments"][0]="/usr/bin/g++-16"
        db.write_text(json.dumps(rows))
        self.assertEqual(json.loads(report("--json",*opts))["shared"],0)
        assumed=json.loads(report("--json","--assume-igxx",*opts))
        self.assertEqual((assumed["changed"],assumed["shared"]),(9,9))
        keep.write_text("void body() {}\n")
        self.assertEqual(json.loads(report("--json","--assume-igxx",*opts))["keep"],"no_prefix")

    def test_unsupported_inputs(self):
        with self.assertRaises(ValueError):
            merge.lexer(b"")
        with self.assertRaises(ValueError):
            merge.files(b"",b"")
        with self.assertRaises(ValueError):
            assemble.planner("unexpected planner")
        with self.assertRaises(ValueError):
            assemble.session("unexpected session")


if __name__=="__main__":
    main()
