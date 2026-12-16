#!/usr/bin/env python3
"""Make an offline, dependency-free report from the 0.3.0 measurement files."""
from argparse import ArgumentParser
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIGS = ("Debug", "RelWithDebInfo", "Release")
LABELS = {
    "zlib": "zlib",
    "fmtlib": "fmt",
    "ninja-build": "Ninja",
    "ninja": "Ninja",
    "qt": "QCustomPlot",
    "qcustomplot": "QCustomPlot",
    "eigen": "Eigen",
    "fmt": "fmt",
}


def read(name):
    return json.loads((HERE/"measurements"/(name+".json")).read_text())


def measurements():
    result = {}
    for setup in ("core", "installed"):
        for config in CONFIGS:
            trials = read(setup+"-"+config)["trials"]
            rows = []
            for t in trials:
                rows.append(dict(title=LABELS[t["name"].split()[1]], data=t["ms"]))
            result[setup+config] = rows
    for ref in ("stock", "v023"):
        docs = read(ref+"-v030")
        for field in ("wall_ms", "peak_kib"):
            rows = []
            for t in docs["trials"]:
                d = {tag: [run[tag][field] for run in t["samples"]] for tag in docs["labels"]}
                rows.append(dict(title=LABELS[t["name"]]+" · "+t["source"], data=d))
            result[field+ref] = rows
    return result


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    template = (HERE/"report.html.in").read_text()
    encoded = json.dumps(measurements(), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    args.output.write_text(template.replace("@@DATA@@", encoded))
