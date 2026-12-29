#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Routing boundaries, compiler identity, C++ sources and debug output."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import check_apps as apps
from check_apps import runtime
from check_trials import COLD, image, inject, probe_data, read, source, source_data
import planner
import routes


class Plans(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.base=self.root/"build"
        self.base.mkdir()
        p=Path(planner.__file__)
        source=image.transform("planner.py",p.read_bytes())
        # Use the exact transformation applied to the isolated package.
        namespace={"__name__":"test_planner"}
        exec(compile(source,"planner.py","exec"),namespace)
        self.select=namespace["select"]

    def group(self,flags,inside=False,env=None):
        folder=self.base/"qmlcache" if inside else self.root
        folder.mkdir(exist_ok=True)
        rows=[]
        for i,f in enumerate(flags):
            src=folder/(chr(97+i)+("_qml" if inside else "")+".cpp")
            src.write_text('#include "shared.h"\nint n='+str(i)+';\n')
            name=str(src)
            output="CMakeFiles/t.dir/"+src.name+".o"
            cmd=["/usr/bin/ig++","-O0",*f,"-o",output,"-c",name]
            rows.append(dict(directory=str(self.base),output=output,arguments=cmd,file=name))
        selected=self.select(rows,self.base,env or {},3)
        for key,t in selected.items():
            self.assertEqual(key,routes.signature(self.base,t.command,env or {}))
        return sorted(t.mode for t in selected.values())

    def test_routes(self):
        for opts in (["-g"],["-g1"],["-g2"],["-g","-gdwarf-4"],["-ggdb"],["-gdwarf-5"],
                     ["-g0","-g"],["-g","-g0"]):
            with self.subTest(flags=opts):
                self.assertEqual(self.group([opts]*3),["literal"]*3)
                self.assertEqual(self.group([opts]*3,inside=True),[])
        self.assertEqual(self.group([["-g0"]]*3,inside=True),["qml"]*3)
        self.assertEqual(self.group([["-g"]]*3,env={"COMPILER_PATH":""}),[])

    def test_unhandled(self):
        for opts in (["-g3"],["-g3","-g0"],["-gdwarf-4","-g3"],["-g3","-g"]):
            self.assertEqual(self.group([opts]*3),["single"]*3)
        for opts in (["-gsplit-dwarf"],["-ggdb3"],["-g","-flto"],["-g","-gdwarf-2"]):
            self.assertEqual(self.group([opts]*3),[])

    def test_exact_order(self):
        self.assertEqual(self.group([["-g","-gdwarf-4"]]*2+[["-gdwarf-4","-g"]]),["single"]*3)

    def test_identity(self):
        source(None)
        for name in image.BASE:
            with self.assertRaises(ValueError):
                image.transform(name,b"changed input")
        with self.assertRaises(ValueError):
            inject.generate(inject.OLD.encode())
        a,b=[runtime(COLD,k)["runtime"] for k in (False,True)]
        self.assertEqual(set(a),set(b))
        self.assertEqual(set(image.BASE),{name for name in a if a[name]!=b[name]})

    def test_pilot(self):
        def check(doc):
            return probe_data(doc,COLD,"sdk",3,("normal","v4","verbose"))
        original=read("pilot")
        self.assertEqual(check(original),(6,3))
        for kind in ("object","header","sections","refusal","clock"):
            d=deepcopy(original)
            a,b,c=d["runs"]
            if kind=="object":
                a["records"][2]["candidate"]["obj"]="0"*64
            elif kind=="header":
                b["inputs"]["files"][1]["header"]="0"*64
            elif kind=="sections":
                b["records"][0]["debug"].append(".debug_line_str")
            elif kind=="refusal":
                c["records"][0]["candidate"]["status"]=0
            else:
                a["batch_ns"]=1
            with self.subTest(kind=kind),self.assertRaises(ValueError):
                check(d)

    def test_real_inputs_and_generated_files(self):
        doc=read("utils")
        engine=doc["compiler"]["cc1plus"]
        self.assertEqual(probe_data(doc,engine,"utils",79,("normal",)),(79,0))
        for case in ("tool","generated","input","header"):
            d=deepcopy(doc)
            if case=="tool":
                d["moc"]["tool"]="0"*64
            elif case=="generated":
                del d["moc"]["files"]["wizard.moc"]
            elif case=="input":
                d["moc"]["files"]["moc_completingtextedit.cpp"]["source"]="1"*64
            else:
                d["runs"][0]["inputs"]["files"][-1]["header"]="2"*64
            with self.subTest(case=case),self.assertRaises(ValueError):
                probe_data(d,engine,"utils",79,("normal",))

    def test_bad_line_table(self):
        clean=read("locations")
        engine=read("pair")["exp"]["compiler"]["cc1plus"]
        self.assertEqual(source_data(clean,engine),(81,8))
        for kind in ("line","version","file","bytes","wrong editor","refusal"):
            d=deepcopy(clean)
            branch=d["groups"][-1]
            row=branch["updates"][0]
            if kind=="line":
                row["line"]=888
            elif kind=="version":
                row["version"]=4
            elif kind=="file":
                row["location"]="a.cpp"
            elif kind=="bytes":
                row["trial"]["obj"]="4"*64
            elif kind=="wrong editor":
                branch["updates"][-1]=deepcopy(branch["files"][1])
            else:
                d["refusals"][0]["trial"]["obj"]="0"*64
            with self.subTest(kind=kind),self.assertRaises(ValueError):
                source_data(d,engine)

    def test_bad_cmake_run(self):
        clean=read("pair")
        engine=read("locations")["compiler"]["cc1plus"]
        for kind in ("driver","worker","edit","package","order","missing link","plan","coverage","wrong output"):
            d=deepcopy(clean)
            run=d["runs"][1]
            if kind=="driver":
                d["reference"]=d["exp"]["compiler"].copy()
            elif kind=="worker":
                d["exp"]["runtime"]["workers.py"]=d["lab3"]["runtime"]["workers.py"]
            elif kind=="edit":
                d["edits"][4]=deepcopy(d["edits"][1])
            elif kind=="package":
                d["lab3"]["version"]=d["exp"]["version"]
            elif kind=="order":
                d["runs"].reverse()
            elif kind=="missing link":
                run["steps"][0]["ninja"]["edges"]["link"]=0
            elif kind=="plan":
                run["report"]["steps"][0]["groups"]=23
            elif kind=="coverage":
                run["report"]["steps"][2]["reused"]=0
            else:
                run["steps"][-1]["products"]=run["steps"][-2]["products"]
            with self.subTest(kind=kind),self.assertRaises(ValueError):
                apps.verify(d,engine,"pair","default")


if __name__=="__main__":
    unittest.main()
