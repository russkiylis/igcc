#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import json
import shutil
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, main, skipUnless
from unittest.mock import patch

import check_members as reader
import verify_thin as v


def sample():
    meta=json.loads((v.RESULTS/"identity.json").read_text())
    return v.read(v.RESULTS/"debug-screen.json.gz",meta["reports"]["debug-screen"])


class Archives(TestCase):
    def setUp(self):
        self.doc=sample()

    def test_control(self):
        result=v.validate(self.doc,"debug","screen")
        self.assertEqual(result["gnu"],result["llvm"])

    def test_identity_and_usage(self):
        original=self.doc["runs"][2]
        for fault in ("lib","deps","link","driver","input","order","overlap"):
            with self.subTest(fault=fault):
                d=sample()
                row=d["runs"][2]
                step=row["steps"][2]
                if fault=="lib":
                    step["size"]=d["runs"][0]["steps"][2]["size"]
                elif fault=="deps":
                    step["products"]=original["steps"][1]["products"]
                elif fault=="link":
                    step["ninja"]["edges"]["link"]=0
                elif fault=="driver":
                    d["reference"]["cc1plus"]="f"*64
                elif fault=="input":
                    d["options"]="1"*64
                elif fault=="order":
                    d["members"].reverse()
                else:
                    row["report"]["overlap"]=False
                with self.assertRaises(ValueError):
                    v.validate(d,"debug","screen")

    def test_recipe(self):
        ar,ran=reader.TOOLS["gnu"]
        objs=self.doc["members"]
        a=reader.LIBRARY
        line=" ".join([ar,"qc",a,"--thin",*objs,"&&",ran,a])
        with patch.object(reader,"query",return_value=line):
            self.assertEqual(reader.settings(Path("."),objs,"gnu-thin"),objs)
        for bad in (line.replace(" --thin",""),line.replace(ran,"other"),
                    line.replace(objs[0],objs[-1]),line.replace(" qc "," qcs ")):
            with self.subTest(cmd=bad[:40]),patch.object(reader,"query",return_value=bad):
                with self.assertRaises(ValueError):
                    reader.settings(Path("."),objs,"gnu-thin")

    @skipUnless(all(shutil.which(k) for k in ("cmake","ninja","c++")),"optional generator check")
    def test_cmake_targets(self):
        # This check inspects the property only. See probe for actual Linux builds.
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            shutil.copyfile(reader.MODULE,root/reader.MODULE.name)
            (root/"stub.cpp").write_text("int answer() { return 42; }\n")
            (root/"CMakeLists.txt").write_text("""cmake_minimum_required(VERSION 3.20)
project(local LANGUAGES CXX)
include(igcc-thin.cmake)
add_library(real STATIC stub.cpp)
add_library(unrelated STATIC stub.cpp)
add_library(renamed ALIAS real)
add_library(remote STATIC IMPORTED)
add_library(headers INTERFACE)
set(CMAKE_SYSTEM_NAME "${EXAMPLE_SYSTEM}")
igcc_local_thin_archive("${EXAMPLE}")
get_target_property(opts real STATIC_LIBRARY_OPTIONS)
get_target_property(other unrelated STATIC_LIBRARY_OPTIONS)
if(NOT opts STREQUAL "--thin" OR other)
  message(FATAL_ERROR "wrong property")
endif()
""")
            for target in ("real","renamed","remote","headers","absent","wrong_os"):
                os_name="Other" if target=="wrong_os" else "Linux"
                pick=target if os_name=="Linux" else "real"
                p=subprocess.run(["cmake","-S",".","-B","out","-G","Ninja",
                                  "-DEXAMPLE="+pick,"-DEXAMPLE_SYSTEM="+os_name],
                                 cwd=root,capture_output=True,text=True,timeout=90)
                self.assertEqual(p.returncode==0,target=="real",p.stderr)
                if target!="real":
                    self.assertIn("igcc-thin.cmake:",p.stderr)


if __name__=="__main__":
    main()
