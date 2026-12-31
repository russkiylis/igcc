# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import chdir
from copy import deepcopy
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import run_holdout as r
import verify_holdout as v


def report(reverse=False,changed=True,hits=2):
    rows = []
    order = ["batch","gcc"] if reverse else ["gcc","batch"]
    for name in ("seed","control",order[0],"rewind",order[1]):
        cache = name=="batch"
        image = b"edited" if changed and name in order else b"before"
        rules = {}
        if cache:
            if hits:
                rules["feature"] = hits
            if hits<5:
                rules["unsupported-input"] = 5-hits
        count = hits if cache else 0
        rows.append(dict(stage=name,edges=5,hits=count,compiled=5-count,link_deps=1,
                         setup_ns=23,ninja_ns=77,total_ns=100,lookup_ns=10 if cache else 0,
                         outputs=v.digest(image),noop=True,rules=rules))
    return dict(format=1,jobs=2,measurement=v.measurement(),fixture=v.digest(b"fixture"),steps=rows)


class Verification(unittest.TestCase):
    def test_control_products_unknown(self):
        for reverse in (True,False):
            for changed,hits in ((False,5),(False,0),(True,0),(True,3)):
                data = report(reverse,changed,hits)
                summary = v.validate(data)
                self.assertEqual((summary["changed"],summary["hits"]),(changed,hits))
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"holdout.json"
            r.p.store(path,data)
            self.assertEqual(v.check(path)[1],summary)
            path.write_bytes(path.read_bytes()+b" ")
            with self.assertRaises(ValueError):
                v.check(path)

    def test_reject_wrong_control_and_counters(self):
        original = report()
        for mutate in (lambda x:x.update(measurement=v.digest(b"other revision")),
                       lambda x:x["steps"][2].update(outputs=v.digest(b"incorrect")),
                       lambda x:x["steps"][3].update(noop=False),
                       lambda x:x["steps"][4].update(rules={"feature":1,"observed":4}),
                       lambda x:x["steps"][4].update(total_ns=1000),
                       lambda x:x["steps"][1].update(compiled=2),
                       lambda x:x["steps"][0].update(edges=0)):
            data = deepcopy(original)
            mutate(data)
            with self.assertRaises(ValueError):
                v.validate(data)

    def test_stale_or_missing_depfile(self):
        with TemporaryDirectory() as tmp,chdir(tmp):
            test = SimpleNamespace(outputs={1:Path("demo.o")})
            before = r.dependency_state(test)
            with self.assertRaises(r.Rejected) as issue:
                r.dependency_state(test,before)
            self.assertEqual(r.reason(issue.exception),"missing-depfile")
            Path("demo.o.d").write_text("demo.o: demo.cpp\n")
            before = r.dependency_state(test,before)
            with self.assertRaises(r.Rejected) as issue:
                r.dependency_state(test,before)
            self.assertEqual(r.reason(issue.exception),"stale-depfile")

    def test_timeout_or_diagnostics(self):
        secret = "/private/SECRET/tool"
        timeout = subprocess.TimeoutExpired([secret],.01)
        with patch.object(subprocess,"run",side_effect=timeout),self.assertRaises(subprocess.TimeoutExpired):
            r.invoke({},1)
        self.assertEqual(r.reason(timeout),"timeout")
        self.assertNotIn(secret,r.run_graph.failure(timeout))
        result = SimpleNamespace(returncode=0,stdout=secret.encode(),stderr=b"")
        with patch.object(subprocess,"run",return_value=result),self.assertRaises(r.Rejected) as issue:
            r.invoke({},1)
        self.assertEqual(r.reason(issue.exception),"unexpected-diagnostic")
        self.assertNotIn(secret,str(issue.exception))

    @unittest.skipUnless(shutil.which("c++") and shutil.which("ninja"),"missing build tools")
    def test_real_compiler_error(self):
        with TemporaryDirectory() as tmp,chdir(tmp):
            Path("private.cpp").write_text("#error SECRET\\n\n")
            Path("build.ninja").write_text(
                "rule compile\n  command = c++ -c $in -o $out\n"
                "build private.cpp.o: compile private.cpp\nbuild app: phony private.cpp.o\n")
            with self.assertRaises(r.Rejected) as issue:
                r.invoke(dict(PATH=os.environ["PATH"],LC_ALL="C"),1)
            self.assertEqual(r.reason(issue.exception),"compile-error")
            self.assertNotIn("SECRET",str(issue.exception))
            self.assertNotIn("private.cpp",r.run_graph.failure(issue.exception))
            self.assertFalse(Path("holdout.json").exists())
            Path("private.cpp").write_text("int ok;\n")
            r.invoke(dict(PATH=os.environ["PATH"],LC_ALL="C"),1)


if __name__=="__main__":
    unittest.main()
