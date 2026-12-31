#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the shared crossover protocol on class binding, with the normal parser."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"parmtail"))
from paired import Workload, main

# Byte-identical to earlytypes/scale.py. Cross-checked by test_earlypaired.py.
FORMS = {"fields": "int key%d;", "methods": "int key%d();", "aliases": "using key%d = int;"}


def source(name):
    kind, count = name.split("-")
    body = "\n".join(FORMS[kind] % i for i in range(int(count)))
    return "struct Class {\n" + body + "\n};\nint size(){return sizeof(Class);}\n"


BINDING = Workload("earlytypes", "IGCC_TEST_EARLYTYPES", b"igcc-earlytypes-mode=",
                   tuple(f"{kind}-{n}" for kind in FORMS for n in (512,2048,4096)),
                   tuple(f"{kind}-4096" for kind in FORMS), source,
                   ("-quiet","-std=gnu++20","-nostdinc","-O2","-frandom-seed=1"))


if __name__ == "__main__":
    main(BINDING)
