#!/usr/bin/env python3
"""Review the archived 9k-object experiment without invoking a compiler."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
from statistics import median
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
DATA = HERE / "data/amd64"
BENCH = HERE.parents[1] / "bench/scale"
sys.path.insert(0, str(BENCH))
import link


def validate(data, log):
    need = link.require
    n = data["units"]
    need((n, data["jobs"], data["rounds"], data["machine"]) == (9000, 8, 6, "x86_64"),
         "unexpected run")
    need(link.file_sha(BENCH/"link.py") == data["script"], "measurement script changed")
    with TemporaryDirectory(dir=HERE) as tmp:
        project = link.Project(Path(tmp)/"source", "scale", n)
        need(project.create() == data["source"], "input tree changed")
        need(project.expected() == data["original"]["result"], "wrong numeric oracle")

    # Reconstruct the exact byte layout of this Ninja response, not a general parser.
    names = ["CMakeFiles/edit.dir/main.cpp.o"] + [
        f"CMakeFiles/edit.dir/channel{i:05}.cpp.o" for i in range(n-1)]
    rsp = "\n".join(names) + "  "
    need(len(rsp.encode()) == data["rsp_bytes"]
         and sha256(rsp.encode()).hexdigest() == data["rsp_sha256"], "Ninja response differs")
    link.commands(data["command"], rsp, n)

    original = data["original"]
    mold = data["mold"]
    need(mold["exit"] == 0 and mold["saved_product"] == original
         and mold["arguments"] == 9040 and mold["plugin"] is True, "collect2 capture")
    for value in (original["sha256"], mold["ld_rsp"]):
        need(re.fullmatch("[0-9a-f]{64}", value), "invalid SHA-256")
    need(all(r["same_product"] for r in data["variants"].values()), "missing variant")
    need(list(mold["replays"]) == ["response", "argv"], "direct linker variants")
    for replay in mold["replays"].values():
        need(replay["exit"] == 0 and all(0 < r["wall_ms"] < 180000 and 0 <= r["cpu_ms"] < 3600000
             for r in replay["trials"]), "direct linker timing")
    stages = data["stages"]
    need(list(stages) == ["plan", "null-plan", "time", "perf", "child"], "stage list")
    for name, row in stages.items():
        need(row["exit"] == 0 and 0 < row["wall_ms"] < 180000
             and (row["collect2"] if name.endswith("plan") else row["product"] == original),
             f"stage {name}")

    # The original check validates the random schedule, warmups, products and times.
    out = StringIO()
    with redirect_stdout(out):
        print("Building", n, "files")
        for name, item in data["variants"].items():
            print(name, "warmup", item["wall_ms"], "identical", item["same_product"])
        link.verify(data)
    need(out.getvalue() == log, "transcript differs from JSON")
    print("Offline verification passed. Reconstructed transcript follows.")
    print(out.getvalue(), end="")
    for name in ("argv", "linker"):
        pairs = [(r["driver"]["wall_ms"], r[name]["wall_ms"]) for r in data["trials"]]
        print(name, "paired savings",
              f"{median(a-b for a,b in pairs):.3f} ms, {median(100*(a-b)/a for a,b in pairs):.3f}%")
    for label, replay in mold["replays"].items():
        print("ld.mold", label, f'CPU {median(v["cpu_ms"] for v in replay["trials"]):.2f} ms')
    print("plan difference", round(stages["plan"]["wall_ms"]-stages["null-plan"]["wall_ms"], 3), "ms")
    perf = stages["perf"]
    real = {}
    for line in perf["stats"][1:]:
        _, _, elapsed, key = line.split()
        need(key not in real, "duplicate mold stage")
        real[key] = round(1000 * float(elapsed))
    for key in ("all", "read_input_files", "before_copy", "compute_section_sizes",
                "create_output_sections", "copy", "copy_chunks", "write_build_id"):
        print("mold real", key, real[key], "ms")
    print("external minus internal timer", round(perf["wall_ms"]-real["all"], 1), "ms")


if __name__ == "__main__":
    validate(json.loads((DATA/"link.json").read_bytes()), (DATA/"link.log").read_text())
