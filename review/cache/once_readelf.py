#!/usr/bin/env python3
"""Hash readelf -wi text without exporting debug strings or local source paths."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys


OFFSET = re.compile(rb"(\(indirect string, offset: )(?:0x[0-9a-fA-F]+|[0-9]+)(\))")
OPTION = re.compile(rb" -fdirectives-only(?=[ \t\r\n]|$)")


def summarize(lines):
    raw, adjusted, normalized = sha256(), sha256(), sha256()
    rows = addresses = producers = switches = 0
    for line in lines:
        raw.update(line)
        rows += 1
        # Keep DIE addresses, DW_FORM_line_strp, ranges, other attributes and
        # all string contents. Only the offset of a .debug_str reference moves.
        if b"(indirect string, offset: " in line:
            line, count = OFFSET.subn(rb"\1#\2", line, count=1)
            addresses += count
        adjusted.update(line)
        if b"DW_AT_producer" in line:
            producers += 1
            line, count = OPTION.subn(b"", line)
            switches += count
        normalized.update(line)
    if not rows or not producers:
        raise ValueError("missing DWARF text or producer")
    return dict(rows=rows, offsets=addresses, producers=producers, switches=switches,
                raw=raw.hexdigest(), adjusted=adjusted.hexdigest(), normalized=normalized.hexdigest())


def inspect(folder):
    runs = {}
    for mode in ("direct", "partial", "cache_partial"):
        name = folder/(mode+".o")
        command = ["readelf", "-wi", str(name)]
        with subprocess.Popen(command, stdout=subprocess.PIPE, env=os.environ | {"LC_ALL": "C"}) as proc:
            record = summarize(proc.stdout)
            status = proc.wait()
        if status:
            raise subprocess.CalledProcessError(status, command)
        runs[mode] = record | {"object": sha256(name.read_bytes()).hexdigest()}
    return dict(schema="igcc-ordered-dwarf-1", machine=os.uname().machine, records=runs,
                script=sha256(Path(__file__).read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="g directory inside the once_partial capture")
    try:
        result = inspect(parser.parse_args().folder)
        print(json.dumps(result, indent=2))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
