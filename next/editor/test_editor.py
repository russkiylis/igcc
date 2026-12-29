#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the package's rendered Python, candidate routing and bounded parser slots."""
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import editor as e
import layout
from editor import routes, focus, plan, need
from routes import signature


def reference(rows, folder, env, minimum):
    shared = routes.select(rows, folder, env, minimum)
    if not routes.enabled(env):
        return {}
    used = {str(t.path) for t in shared.values()}
    counts = [Counter(r[k] for r in rows if isinstance(r, dict) and isinstance(r.get(k), str))
              for k in ("file", "output")]
    for row in rows:
        if not isinstance(row, dict):
            continue
        path, output = row.get("file"), row.get("output")
        if (not plan.valid(path) or not plan.valid(output) or path in used
                or counts[0][path] != 1 or counts[1][output] != 1):
            continue
        try:
            # Defer the actual prefix read until we have the exact request.
            # Do not open every generated/missing source to prepare the plan.
            task = focus.command(row, folder, Path(path))
            key = signature(folder, task.command, env)
        except (OSError, ValueError, UnicodeError):
            continue
        need(key not in shared, "duplicate invocation")
        shared[key] = task
    return shared


class Planner(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.folder, self.source = root/"build", root/"src example"
        self.folder.mkdir()
        self.source.mkdir()
        self.pool = e.Slots(root, 2, self.folder)
        self.addCleanup(self.pool.close)
        self.rows = [self.row(n) for n in "abcdef"]
        self.index = e.Index(self.folder, {}, 3, self.pool)
        self.db = self.folder/"compile_commands.json"
        self.db.write_text(json.dumps(self.rows))

    def row(self, name):
        file = self.source/(name+".cpp")
        file.write_text('#include "shared.h"\nint '+name+'() { return 0; }\n')
        output = "CMakeFiles/t.dir/"+file.name+".o"
        args = ["/usr/bin/ig++", "-O0", "-g0" if name in "abc" else "-g",
                "-o", output, "-c", str(file)]
        return dict(file=str(file), directory=str(self.folder), output=output, arguments=args)

    def selected(self, rows=None, env=None):
        rows = self.rows if rows is None else rows
        expected = reference(rows, self.folder, env or {}, 3)
        result = e.select(rows, self.folder, env or {}, 3)
        self.assertEqual(list(result.items()), list(expected.items()))
        return result

    def test_mixed_tasks(self):
        tasks = self.selected()
        self.assertEqual([t.mode for t in tasks.values()], ["literal"]*3+["single"]*3)
        self.assertEqual(len({e.group(t) for t in tasks.values()}),4)
        for key,t in tasks.items():
            self.assertEqual(key,signature(self.folder,t.command,{}))
            self.assertNotEqual(key,signature(self.folder,t.command,{"CPATH":"/extra"}))
            self.assertNotEqual(key,signature(self.folder,t.command+["-g"],{}))
        self.assertFalse(self.selected(env={"COMPILER_PATH":""}))

    def test_repeated_options_and_signatures(self):
        import shlex
        for flags in (["-g0"], ["-D","NAME=a b","-O3","-I","/tmp/h i","-Werror"],
                      ["-g2","-g0","-g3","-fPIC"], ["-D","-g"], ["/item.cpp"], ["-MT","target"],
                      ["-g","-I","-g3"],["-gunknown"],["-I","@args"],["-Dname=\0"],["-I",""],
                      ["-fstack-clash-protection","-Wextra"],["-std=gnu++26","-Werror=unused"]):
            rows = []
            for i,row in enumerate(self.rows):
                args = row["arguments"]
                new = args[:1]+flags+args[-4:]
                updated = dict(row,arguments=new)
                if i%2:
                    updated["command"]=shlex.join(updated.pop("arguments"))
                rows.append(updated)
            for env in ({}, {"LANG":"","HOME":"/tmp/test","CPLUS_INCLUDE_PATH":"/usr/abc"},
                        {"IGCC_CACHE":"1"}, {"LC_ALL":"ξ","CXXFLAGS":"-g","CPATH":""}):
                tasks = self.selected(rows,env)
                for key,t in tasks.items():
                    self.assertEqual(key,signature(self.folder,t.command,env))

    def test_nested_and_generated(self):
        rows = []
        for row in self.rows:
            f = Path(row["file"])
            f.write_text('// X\n#include "'+f.stem+'.h"\nint f();\n')
            f.with_suffix(".h").write_text('#pragma once\n#include "small.h"\nint g();\n')
            q = self.folder/"qmlcache"/(f.stem+"_qml.cpp")
            out = "gen/CMakeFiles/main.dir/qmlcache/"+q.name+".o"
            rows.append(dict(row,file=str(q),output=out,
                             arguments=["/usr/bin/ig++","-O2","-o",out,"-c",str(q)]))
        got = self.selected(rows+self.rows)
        self.assertEqual(Counter(t.mode for t in got.values()),{"nested":3,"single":3,"qml":6})

    def test_bad_paths_and_flags(self):
        row = self.rows[-1]
        for opts in (["-include","file"],["-gfoobar"],["-gsplit-dwarf"],["-MF","custom"],
                     ["-I","-g"],["-Xassembler","-g"],["-flto"],["-fplugin=x"],["@options"]):
            args = row["arguments"][:1]+opts+row["arguments"][1:]
            self.assertFalse(self.selected([dict(row,arguments=args)]),opts)
        for bad in (dict(row,command="duplicate"),dict(row,file={}),dict(row,output=[]),
                    dict(row,directory=str(self.source)),dict(row,file="relative.cpp"),None,
                    dict(row,file=str(self.folder/"a.cpp")),dict(row,file=str(self.source)+"/./f.cpp")):
            self.assertFalse(self.selected([bad]),bad)

    def test_same_source_or_output(self):
        for key in ("file","output"):
            rows = self.rows+[dict(self.rows[4],**{key:self.rows[5][key]})]
            self.assertEqual(len(self.selected(rows)),4)
        for key in ("file","output"):
            rows = self.rows+[dict(self.rows[0],**{key:self.rows[4][key]})]
            tasks = self.selected(rows)
            self.assertEqual(len(tasks),4)
            self.assertTrue(all(t.mode=="single" for t in tasks.values()))

    def test_database(self):
        tasks, used = self.index.read()
        self.assertFalse(used)
        self.assertTrue(self.index.read()[1])
        self.assertFalse(self.index.read(refresh=True)[1])
        self.db.write_text(json.dumps(self.rows[3:]))
        other, used = self.index.read()
        self.assertFalse(used)
        self.assertEqual(len(other),3)
        self.assertNotEqual(other,tasks)
        with patch.object(self.index,"fingerprint",side_effect=[(1,),(2,)]):
            with self.assertRaisesRegex(ValueError,"changed"):
                self.index.read()
        self.db.unlink()
        self.db.symlink_to(self.source/"a.cpp")
        with self.assertRaises(ValueError):
            self.index.read()

    def test_first_step_and_limits(self):
        d,e1,f = list(self.index.read()[0].values())[3:]
        for t in (d,e1,f):
            with self.pool.reserve(t) as lane:
                self.assertEqual(lane.compile(t,False,False,{}),"initial build")
        obj = self.folder/d.output
        obj.parent.mkdir(parents=True)
        obj.touch()
        with self.pool.reserve(d) as lane:
            self.assertIsInstance(lane,e.Lane)
        self.index.read()
        with self.pool.reserve(d) as first:
            first.owner = d
            with self.pool.reserve(e1) as second:
                second.owner = e1
                with self.pool.reserve(f) as busy:
                    self.assertIsNone(busy)
                with self.assertRaises(ValueError):
                    self.pool.begin()
        with self.pool.reserve(f) as lane:
            self.assertEqual(lane.compile(f,False,True,{}),"edit limit")
        with self.pool.reserve(d) as warm:
            self.assertIs(warm,first)
        self.index.read()
        with self.pool.reserve(f) as target:
            self.assertIs(target,second)

    def test_lane_failure_does_not_leak_capacity(self):
        t = list(self.selected().values())[-1]
        for _ in range(2):
            self.pool.begin()
        with self.assertRaises(RuntimeError):
            with self.pool.reserve(t) as slot:
                raise RuntimeError()
        self.assertFalse(slot.busy)
        with self.pool.reserve(t) as lane:
            for ex,result in ((OSError(),"OSError"),(subprocess.TimeoutExpired("cxx",2),"compiler unavailable")):
                lane.owner = t
                with patch.object(e.focus.Focus,"perform",side_effect=ex):
                    self.assertEqual(lane.compile(t,True,True,{}),result)
                self.assertIsNone(lane.owner)

    def test_indirect_input_is_declined(self):
        t = list(self.selected().values())[-1]
        other = self.source/"extra.cpp"
        t.path.rename(other)
        t.path.symlink_to(other)
        lane = self.pool.all[0]
        self.assertEqual(lane.compile(t,False,True,{}),"ValueError")
        shadow = self.source.parent/"shadow"
        shadow.symlink_to(self.source)
        self.assertEqual(lane.compile(replace(t,path=shadow/"extra.cpp"),False,True,{}),"ValueError")

    def test_cold_debug_flag_values(self):
        row = self.rows[-1]
        args = row["arguments"]
        import shlex
        command = shlex.join(args[:2]+["-DNAME=two words","-g3","-g0","-gdwarf-4"]+args[2:])
        text = {k:v for k,v in row.items() if k!="arguments"}
        task, = self.selected([dict(text,command=command)]).values()
        self.assertEqual(task.flags,("-O0","-DNAME=two words","-g3","-g0","-gdwarf-4","-g"))


class Rendering(unittest.TestCase):
    def test_layout(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)/"install"
            layout.render(root)
            repos = {"lab":("main.py","plan.py","measure.py"), "experiments/resume":("driver.py",),
                     "experiments/watch":("branch.py",)}
            for repo,files in repos.items():
                for name in files:
                    shutil.copyfile(layout.HERE.parent/repo/name, root/name)
            def call(*args):
                p = subprocess.run([sys.executable, "-IB", root/"entry.py", *args],capture_output=True,text=True)
                self.assertEqual(p.returncode,0,p.stderr)
                return p.stdout
            self.assertEqual(call("--version").strip(),"igcc-lab "+layout.VERSION)
            self.assertIn("edit",call("--help"))
            self.assertIn("--interactive",call("build","--help"))
            self.assertNotIn("--interactive",call("edit","--help"))
            self.assertIn("Press Enter",call("edit","--help"))
            code = """import sys,json,io
sys.path.insert(0,sys.argv[1])
import editor,session
from record import Progress
out=io.StringIO()
p=Progress(out)
doc=dict(mode="edit",steps=[])
for v in ([],[1,3],["é"],[list(range(200))],[]):
    doc["steps"].extend(v)
    p.save(doc)
    if json.loads(out.getvalue()) != doc:
        raise ValueError("incomplete checkpoint")
doc["close_ns"]=12345
p.save(doc)
if json.loads(out.getvalue()) != doc:
    raise ValueError("incomplete report")
"""
            subprocess.run([sys.executable,"-IB","-c",code,root],check=True)

    def test_private_record(self):
        from record import Progress
        from tempfile import TemporaryFile
        with TemporaryFile(mode="w+",encoding="ascii") as f:
            p = Progress(f)
            data = {"mode":"edit", "steps":[{"contexts":["↗",123]}]}
            p.save(data)
            with self.assertRaises(ValueError):
                p.save(dict(data,steps=[]))
            with self.assertRaises(ValueError):
                p.save(dict(data,mode="build"))
            data["steps"].append({"status":1,"event":"ошибка"})
            data["close_ns"]=1
            p.save(data)
            f.seek(0)
            self.assertEqual(json.load(f), data)
            with self.assertRaises(ValueError):
                p.save(data)

    def test_no_guessing(self):
        for source in ("", "test test"):
            with self.assertRaises(ValueError):
                layout.change(source, "test", "replace")
        with patch.dict(layout.PINS, {"session.py":"a"*64}):
            with self.assertRaises(ValueError):
                layout.session()


if __name__ == "__main__":
    unittest.main()
