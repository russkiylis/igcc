# SPDX-License-Identifier: GPL-3.0-or-later
"""Drive the real CMake/Ninja graph through a tiny local, test-only launcher."""
from contextlib import chdir
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import dispatch
import ninja_graph as g
import run_graph


def script(path,body):
    path.write_text(f"#!{sys.executable} -B\n"+body)
    path.chmod(0o700)
    return path


def client(folder):
    return script(folder/"launcher",f"""
import os, socket, sys
sys.path.insert(0,{str(Path(g.routes.__file__).parent)!r})
import routes
endpoint = os.environ.get('IGCC_LAB_SESSION')
if not endpoint:
    os.execv(sys.argv[1],sys.argv[1:])
with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as channel:
    channel.connect(endpoint)
    channel.sendall(routes.signature(os.getcwd(),sys.argv[1:],os.environ))
    reply = channel.recv(1)
if reply==b'D':
    del os.environ['IGCC_LAB_SESSION']
    os.execv(sys.argv[1],sys.argv[1:])
if reply!=b'C':
    sys.exit(1)
""")


def trace_driver(folder,compiler):
    return script(folder/"trace",f"""
from pathlib import Path
import os,sys
for name in {g.j.CHANNELS!r}:
    Path(os.environ[name]).write_text(sys.argv[-1])
os.execv({compiler!r},[{compiler!r},*sys.argv[1:]])
""")


class LocalHandler(dispatch.Handler):
    # The deployed endpoint checks SO_PEERCRED on Linux. This adapter is
    # confined to the macOS unit test, which has no Linux client binary.
    def handle(self):
        sock = self.request
        self.request = SimpleNamespace(
            getsockopt=lambda *args:struct.pack("3i",os.getpid(),os.geteuid(),os.getgid()),
            settimeout=sock.settimeout,recv=sock.recv,sendall=sock.sendall)
        super().handle()


class Store:
    def __init__(self):
        self.items = {}

    def publish(self,test,src,result,seed):
        for name in g.j.native.LOGS:
            if Path(name).read_text()!=str(src):
                raise ValueError("crossed traces")
        self.items[src] = result[2:]
        return g.digest(result[2]),{"rule":"candidate"}

    def get(self,key):
        return self.items[key][0]


class Requests(unittest.TestCase):
    def test_delegation_or_interruption(self):
        with TemporaryDirectory() as tmp,chdir(tmp):
            launcher = client(Path.cwd())
            argv = [launcher,sys.executable,"-B","-c",
                    "import os\nassert 'IGCC_LAB_SESSION' not in os.environ\n"
                    "with open('calls','a') as stream:\n stream.write('one\\n')"]
            log = Path("calls")
            handler = LocalHandler if sys.platform=="darwin" else dispatch.Handler
            problem = RuntimeError("retained locally")
            for outcome in (False,None,problem,0):
                def serve(key):
                    self.assertEqual(len(key),32)
                    if outcome is problem:
                        raise problem
                    return outcome
                test = SimpleNamespace(tool=SimpleNamespace(env={"PATH":os.environ["PATH"]}))
                step = SimpleNamespace(test=test,errors=[],serve=serve,finish=lambda:None)
                run = None
                try:
                    with patch.object(dispatch,"Handler",handler), \
                         patch.object(socket,"SO_PEERCRED",getattr(socket,"SO_PEERCRED",0),create=True), \
                         dispatch.endpoint(step) as active:
                        run = subprocess.run(argv,env=active,capture_output=True,timeout=10)
                except (RuntimeError,ValueError) as exc:
                    self.assertIs(exc,step.errors[0])
                    if outcome is problem:
                        self.assertIs(exc,problem)
                        self.assertEqual(str(exc),"retained locally")
                    else:
                        self.assertIs(type(outcome),int)
                if outcome is None or outcome is False:
                    self.assertEqual((run.returncode,step.errors),(0,[]))
                else:
                    self.assertEqual(len(step.errors),1)
                    self.assertNotEqual(run.returncode,0)
                self.assertEqual(log.read_text(),"one\n")

    def test_private_failures(self):
        try:
            raise ValueError("/private/SECRET /usr/bin/compiler")
        except Exception as exc:
            message = run_graph.failure(exc)
        self.assertIn("ValueError",message)
        self.assertNotIn("SECRET",message)
        self.assertNotIn("/",message)

    @unittest.skipUnless(all(shutil.which(p) for p in ("c++","cmake","ninja")),"missing build tools")
    def test_live_graph(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            work = root/"b"
            work.mkdir(mode=0o700)
            one,two = (root/"first.cpp",root/"second.cpp")
            header = root/"number.h"
            header.write_text("#define VALUE 1\n")
            one.write_text('#include "number.h"\nint a(){return 1;}\n')
            two.write_text('#include "number.h"\nint b(){return VALUE;}\n')
            main = root/"probe.cpp"
            main.write_text("int a(),b(); int main(){return a()!=1 || (b()!=1 && b()!=7);}\n")
            compiler = shutil.which("c++")
            launcher = client(root)
            env = dict(PATH=os.environ["PATH"],LC_ALL="C",TMPDIR=str(root),ZERO_AR_DATE="1")
            tool = SimpleNamespace(ref=compiler,trial=trace_driver(root,compiler),env=env,identities={})
            flags = ("-O0","-fPIC") + (("-isysroot/",) if sys.platform=="darwin" else ())
            base = SimpleNamespace(tool=tool,header=header,flags=flags)
            with chdir(work):
                g.run(env,[compiler,"-c",main,"-o",g.PROBE])
                g.configure(base,[one,two],launcher,work/"fixture",smoke=True)
                test = g.Plan(base,[one,two],launcher)
                old,new = Store(),Store()
                before = b""
                vectors = []
                for stage,value in enumerate((1,7,1,7)):
                    header.write_text(f"#define VALUE {value}\n")
                    if stage in (0,3):
                        step = (dispatch.Dispatch(test,old) if stage==0 else
                                dispatch.Dispatch(test,new,cache=old,hits={one:(one,old.items[one][1])}))
                        handler = LocalHandler if sys.platform=="darwin" else dispatch.Handler
                        with patch.object(dispatch,"Handler",handler), \
                             patch.object(socket,"SO_PEERCRED",getattr(socket,"SO_PEERCRED",0),create=True), \
                             dispatch.endpoint(step) as active:
                            g.ninja(test,2,active)
                        self.assertEqual(step.seen,{one,two})
                        self.assertFalse((work/"session.sock").exists())
                    else:
                        g.ninja(test,2)
                    before = g.check_edges(test,before)
                    g.check_noop(test,2,before)
                    g.run(env,[g.APP.absolute()])
                    vectors.append((g.graph(test),g.APP.read_bytes(),g.ARCHIVE.read_bytes(),
                                    [(o.read_bytes(),g.depfile(o).read_bytes()) for o in test.outputs.values()]))
                self.assertEqual(set(old.items),{one,two})
                self.assertEqual(set(new.items),{two})
                self.assertEqual(vectors[0],vectors[2])
                self.assertEqual(vectors[1],vectors[3])
                self.assertNotEqual(vectors[0],vectors[1])
                self.assertEqual(len({x[0] for x in vectors}),1)
                with self.assertRaises(ValueError):
                    step.serve(b"invalid")
                with self.assertRaises(ValueError):
                    step.serve(next(iter(test.keys)))


if __name__=="__main__":
    unittest.main()
