#!/usr/bin/env python3
"""Offline cross-check of the two Intel subobject probes, without invoking a compiler."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

import subobjects as positive
import subobjects_ice as ice

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "subobjects"
EMPTY = hashlib.sha256(b"").hexdigest()
DIGESTS = {
    "subobjects-b": "5c1c91ce709f1bb576bca21ce1dbf2d1cd8e9d89d7565bd8720f1adf46d8f0af",
    "ice-sub-raw": "96a101d1574fd6a69422d09edf6c6169f2fe3f2d04caf35771987f6d75667284",
    "ice-sub-original": "9230ffb93a3c50cd804939a7f2bc67517624de4184b96d67bfeee8fb4c28420d",
    "ice-sub-staged": "f464ccc402e5707dfc5016242b8c876eda6e9f9d02a3e8dc1e1881fd64981060",
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read(name):
    data = (DATA / (name + ".json")).read_bytes()
    require(hashlib.sha256(data).hexdigest() == DIGESTS[name], "changed report: " + name)
    return json.loads(data)


def check_positive(report, raw):
    require(report["script"] == positive.sha(HERE / "subobjects.py")
            and report["source"] == positive.sha(positive.SOURCE)
            and report["flags"] == positive.FLAGS, "positive test has changed")
    require(report["frontends"] == {"base": raw["control"]["sha256"], "candidate": raw["vis"]["sha256"]},
            "wrong positive frontends")
    require(report["matched"] and report["sensitive"] == {"base": True, "candidate": True}
            and set(report["results"]) == {"both"}, "positive comparison failed")
    pair = report["results"]["both"]
    require(positive.sensitive(**pair), "insensitive test")
    main, header = pair["main"], pair["header"]
    require(main["warnings"] == [] and len(header["warnings"]) == 1
            and "API::local" in header["warnings"][0]
            and "[-Wsubobject-linkage]" in header["warnings"][0], "wrong diagnostic")
    require(main["tags"] == header["tags"] and Counter((t["bind"], t["visibility"]) for t in main["tags"])
            == {("LOCAL", "DEFAULT"): 2, ("WEAK", "DEFAULT"): 1, ("WEAK", "HIDDEN"): 1},
            "incorrect recorded symbols")
    a, b = main["sha256"], header["sha256"]
    require(a["stdout"] == b["stdout"] == a["stderr"] == EMPTY != b["stderr"]
            and a["deps"] != b["deps"] and a["object"] == b["object"] != EMPTY
            and a["symbols"] == b["symbols"] != EMPTY, "unexpected main/header digests")


def check_ice(report, raw, driver, staged):
    require(report["source"] == ice.ORIGINAL == positive.sha(ice.SOURCE)
            and report["script"] == positive.sha(HERE / "subobjects_ice.py")
            and report["flags"] == positive.FLAGS and report["driver"] == driver
            and report["target"] == "x86_64-linux-gnu" and report["site"] == ice.SITE,
            "wrong ICE test metadata")
    require(report["expected_ice_reproduced"] and report["require_candidate_trace"] is staged,
            "incorrect ICE mode")
    roles = {"system": "system", "base": "pilot" if staged else "control",
             "candidate": "exp1" if staged else "vis"}
    require(set(roles) == set(report["results"]), "wrong frontend set")
    for role, key in roles.items():
        result = report["results"][role]
        original = raw[key]
        require(result["cc1plus"] == original["sha256"] and
                result["main"] == {"exit": 0, "object_created": True, "ok": True},
                "failed primary file: " + key)
        # The initial logs contain stderr and status, not the object or stdout.
        # The isolated second runs independently checked those two properties.
        header = result["header"]
        traced = key in ("system", "exp1")
        decoded = ice.diagnose(original["code"], original["stderr"], header["object_created"],
                               header["stdout_empty"], traced)
        require(decoded == header and decoded["reproduced"]
                and decoded["trace"] == ("confirmed" if traced else "missing"),
                "raw diagnostic disagrees with repetition: " + key)


def main():
    raw = read("ice-sub-raw")
    require(set(raw) == {"system", "control", "vis", "pilot", "exp1"}
            and len({r["sha256"] for r in raw.values()}) == 5
            and all(re.fullmatch("[0-9a-f]{64}", r["sha256"]) for r in raw.values()),
            "wrong raw frontend hashes")
    good = read("subobjects-b")
    check_positive(good, raw)
    check_ice(read("ice-sub-original"), raw, good["driver"], False)
    check_ice(read("ice-sub-staged"), raw, good["driver"], True)
    print(json.dumps(dict(positive_modes=2, distinct_frontends=len(raw), repeated_ice_trials=6,
                          named_traces=sorted(k for k, r in raw.items() if ice.FRAME.search(r["stderr"])))))


if __name__ == "__main__":
    main()
