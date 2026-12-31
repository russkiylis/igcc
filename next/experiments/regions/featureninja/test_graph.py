# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import chdir
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import ninja_graph as g
import probe_deps


class Smoke(unittest.TestCase):
    @unittest.skipUnless(all(shutil.which(p) for p in ("c++","cmake","ninja")),"missing build tools")
    def test_graph(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            src = folder/"src"
            build = folder/"build"
            src.mkdir()
            build.mkdir()
            include = build/"qt6"
            include.mkdir()
            header = include/"value.h"
            header.write_text("#define VALUE 1\n")
            sources = [src/"a.cpp",src/"b.cpp"]
            for path in sources:
                path.write_text('#include "value.h"\nint '+path.stem+'(){return VALUE;}\n')
            probe = folder/"probe.cpp"
            probe.write_text("int a(),b(); int main(){return a()!=b();}\n")
            env = dict(PATH=os.environ["PATH"],LC_ALL="C",TMPDIR=str(folder))
            compiler = shutil.which("c++")
            tool = SimpleNamespace(ref=compiler,trial=compiler,env=env,identities={})
            base = SimpleNamespace(tool=tool,header=header,
                                   flags=("-g","-O0","-fPIC","-DDEMO","-isystem"+str(include)))
            if sys.platform=="darwin":
                # Keep the tiny fixture free of Clang's implicit SDKSettings dependency.
                base.flags += ("-isysroot/",)
            with chdir(build):
                g.run(env,[compiler,"-c",probe,"-o",g.PROBE])
                launcher = Path("/usr/bin/env")
                g.configure(base,sources,launcher,folder/"fixture",smoke=True)
                test = g.Plan(base,sources,launcher)
                signatures = test.binding(sources)
                before = b""
                digests = []
                for value in (1,7,1):
                    header.write_text(f"#define VALUE {value}\n")
                    g.ninja(test,2)
                    before = g.check_edges(test,before)
                    g.check_noop(test,2,before)
                    g.run(env,[g.APP.absolute()])
                    digests.append(g.graph(test))
                    for source,obj in test.outputs.items():
                        raw = g.depfile(obj).read_bytes()
                        dep = test.target(source,raw,restore=False)
                        self.assertEqual(test.target(source,dep,restore=True),raw)
                    self.assertEqual(test.binding(sources),signatures)
                self.assertEqual(len(set(digests)),1)
                # Force Ninja's real log compactor without extra compilations.
                header_line,rows = before.split(b"\n",1)
                expanded = header_line+b"\n"+rows*128
                g.NINJA_LOG.write_bytes(expanded)
                g.check_noop(test,2,expanded)
                self.assertLess(len(g.NINJA_LOG.read_bytes()),len(expanded))
                with self.assertRaises(ValueError):
                    test.target(sources[0],raw,restore=False)

    def test_compaction_is_exact(self):
        start = b"# ninja log v6\n"
        first = b"0\t3\t120\ta.o\t1\n"
        newer = b"1\t9\t140\ta.o\t2\n"
        second = b"2\t6\t160\tb.o\t3\n"
        initial = start+first+second+newer
        target = ("a.o","b.o")
        g.compacted(initial,start+newer+second,target)
        for bad in (start+first+second,start+newer,start+second+newer+second,
                    start+newer.replace(b"140",b"141")+second,start+second+newer[:-1]):
            with self.assertRaises(ValueError):
                g.compacted(initial,bad,target)

    def test_dependency_spelling(self):
        with TemporaryDirectory() as tmp,chdir(tmp):
            location = Path.cwd()/"qt6"/"QtCore"
            location.mkdir(parents=True)
            header = location/"qtcore-config.h"
            header.touch()
            alias = "qt6/QtCore/../QtCore/qtcore-config.h"
            text = "unit.o: #deps 1, deps mtime 10 (VALID)\n    "+alias+"\n"
            fields = probe_deps.counts(text)
            self.assertEqual(fields["resolved"],1)
            self.assertEqual(fields["literal"],0)
            self.assertEqual(fields["same_inode"],1)
            self.assertNotIn("unit.o",str(fields))

    def test_linker_depfile(self):
        test = SimpleNamespace(tool=SimpleNamespace(env={}),header=Path("/f/qt.h"),
                               outputs={Path("/f/a.cpp"):Path("CMakeFiles/x/a.cpp.o")})
        obj = "CMakeFiles/x/a.cpp.o: #deps 2, deps mtime 1 (VALID)\n    /f/a.cpp\n    /f/qt.h\n"
        link = "app: #deps 3, deps mtime 2 (VALID)\n    probe.o\n    libcommands.a\n    /libs/qt.so\n"
        target = "app: CXX_EXECUTABLE_LINKER__app_\n"

        def snapshot(extra,rule=target):
            with patch.object(g,"run",side_effect=[(obj+"\n"+extra).encode(),rule.encode()]):
                return g.graph(test)

        plain,none = snapshot("")
        signed,one = snapshot(link)
        self.assertEqual((none,one),(0,1))
        self.assertNotEqual(plain,signed)
        self.assertNotEqual(snapshot(link.replace("qt.so","other.so"))[0],signed)
        for invalid in (link.replace("app:","another:"),link.replace("probe.o","wrong.o"),
                        link.replace("libcommands.a","wrong.a"),link.replace("VALID","STALE"),
                        link.replace("#deps 3","#deps 1"),link+"\n"+link):
            with self.assertRaises(ValueError):
                snapshot(invalid)
        with self.assertRaises(ValueError):
            snapshot(link,"app: CUSTOM_COMMAND\n")

    def test_no_cmake_code(self):
        for item in ("$(echo BAD)","/foo/with space","$"+"{name}","x\nbad"):
            with self.assertRaises(ValueError):
                g.safe(item)


if __name__=="__main__":
    unittest.main()
