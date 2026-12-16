#!/usr/bin/env python3
"""Two genuine, controlled ICEs with the installed pilot and two with the staged driver."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import platform
import re
import subprocess
import tempfile

import smoke

require = smoke.require
PUBLIC_KEYS = {"schema", "time_utc", "arch", "tool", "stage", "kind", "bucket", "code",
               "duration_ms", "stderr_bytes", "build", "options"}
WRAPPERS = {"internal_error", "internal_error_no_backtrace", "fancy_abort", "crash_signal"}


def run_case(tmp, logger, label, driver, frontend):
    work = tmp/label
    work.mkdir()
    (work/smoke.SOURCE).write_bytes((tmp/smoke.SOURCE).read_bytes())
    baseline = smoke.run_case(work, str(driver), frontend)
    if label == "experiment":
        smoke.check_case(baseline)
    else:
        require(not baseline["named_frames"], "unexpected frames in pilot")
    log = work/"log"
    env = smoke.ENV | {"HOME": str(work), "TMPDIR": str(work), "IGCC_LOG_DIR": str(log)}
    bid = (sha256(Path("/usr/share/doc/igcc/build-info").read_bytes()).hexdigest()[:16]
           if label == "pilot" else None)
    frames = [n for n in baseline["named_frames"] if n not in WRAPPERS][:4]
    for i in (1, 2):
        proc = subprocess.run([logger, driver, *smoke.FLAGS], cwd=work, env=env,
                              capture_output=True, timeout=45)
        require(baseline["exit"] == proc.returncode == 1 and not proc.stdout and
                not (work/"test.o").exists(), "unexpected exit")
        normalize = lambda text: re.sub(r"(?m)^0x[0-9a-f]+ ", "0xADDR ", text)
        require(normalize(baseline["stderr"]) == normalize(proc.stderr.decode()),
                "diagnostics changed beyond addresses")
        records = [json.loads(f.read_bytes()) for f in log.glob("*.json")]
        require(len(records) == i, "lost or duplicate incident")
        for event in records:
            content = json.dumps(event)
            require(set(event) == PUBLIC_KEYS and event["build"] == bid and event["code"] == 1
                    and event["arch"] == platform.machine() and event["schema"] == 1
                    and event["stage"] == "object" and event["kind"] == "internal"
                    and event["tool"] == "ig++", "invalid event fields")
            require(all(s not in content for s in [str(tmp), smoke.SOURCE, "cp/pt.cc",
                        "tsubst_pack_expansion", "test.o", "0x", *frames]), "private data in event")
    result = subprocess.run([logger, "--summary", "--json", "--by-build"],
                            cwd=work, env=env, capture_output=True, check=True, timeout=15)
    summary = json.loads(result.stdout)
    group, = summary["groups"]
    require(summary["events"] == group["count"] == 2 and not summary["ignored"] and
            all(group[k] == records[0][k] for k in ("stage", "kind", "bucket", "tool", "build")),
            "grouping failed")
    if label == "experiment":
        require(len(frames) >= 2 and group["bucket"] == sha256(
                b"internal/frames-v1/" + b"\0".join(x.encode() for x in frames)).hexdigest()[:20],
                "frame fingerprint not used")
    return dict(cc1plus=baseline["cc1plus_sha256"], frames=len(frames), group=group)


def main():
    parser = ArgumentParser(description=__doc__)
    for arg in ("input", "logger", "staged_bin", "staged_front", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    require(not args.output.exists(), "new output path required")
    source = args.input.read_bytes()
    smoke.check_source(source)
    logger = args.logger.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="igcc-incident-") as d:
        tmp = Path(d)
        (tmp/smoke.SOURCE).write_bytes(source)
        pilot = run_case(tmp, logger, "pilot", Path("/usr/bin/ig++"), smoke.INSTALLED)
        experiment = run_case(tmp, logger, "experiment", args.staged_bin.resolve()/"ig++",
                              args.staged_front.resolve()/"cc1plus")
        require(pilot["group"]["bucket"] != experiment["group"]["bucket"], "same group")
        report = dict(source=smoke.SHA256, logger=sha256(logger.read_bytes()).hexdigest(),
                      pilot=pilot, experiment=experiment)
    with args.output.open("x") as out:
        out.write(json.dumps(report, indent=2)+"\n")
    print("Two groups, two incidents each, verified frame fingerprint and metadata")


if __name__ == "__main__":
    main()
