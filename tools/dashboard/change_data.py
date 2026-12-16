"""Public project notes only. The HTTP request never supplies a path."""
import json
import re
from pathlib import Path

SETS = ("core", "driver", "research", "experiments")
PATCHES = ("ggc-headroom", "skip-namespace", "line-resume", "pch-close", "pch-defns",
           "amd64-scanner", "amd64-memory")
# Files are explicitly selected here. Catalogue references cannot add new reads.
EXPERIMENTS = (
    "members/counts", "members/pivot",
    "bindings/direct", "bindings/previous", "cache/cpp", "cache/once",
    "includes/once-list", "macro/fused", "macro/packed", "macro/sized", "walk/visibility2",
    "directives/raw-end", "directives/terminal-cr", "gc/drop", "gc/adaptive", "gc/budget", "lexer/bidi-named",
    "lexer/token-range", "options/pragma", "options/targets", "pch/buffer", "qt-codegen/order",
    "simd/dispatch", "simd/dispatch-v2", "simd/dispatch-lut", "substitution/canonical", "template-hash/word", "types/layout",
)
STATES = ("shipped", "testing", "shelved", "separate", "measured")
AREAS = ("core", "preprocessor", "build", "driver", "package", "tools")
KEYS = ("id", "state", "area", "version", "title", "what", "impact", "proof", "refs")
PATH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_+./-]*")
PRIVATE = re.compile(r"/(?:Users|home)/|(?:\d{1,3}\.){3}\d{1,3}\b|[\x00-\x1f\ud800-\udfff]")


def validate(rows):
    if not isinstance(rows, list):
        raise ValueError("Expected a list of compiler changes")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or row.keys() != set(KEYS):
            raise ValueError("Wrong fields in compiler changes")
        for field in KEYS[:-1]:
            val = row[field]
            if not isinstance(val, str) or not val.strip() or len(val) > 650 or PRIVATE.search(val):
                raise ValueError("Unexpected text in " + field)
        code = row["id"]
        if code in seen or not re.fullmatch(r"[a-z][a-z0-9-]{1,59}", code):
            raise ValueError("Invalid or duplicate id " + code)
        seen.add(code)
        if row["state"] not in STATES or row["area"] not in AREAS:
            raise ValueError("Bad classification in " + code)
        paths = row["refs"]
        if not isinstance(paths, list) or not 1 <= len(paths) <= 10:
            raise ValueError("Missing evidence in " + code)
        for p in paths:
            if (not isinstance(p, str) or not PATH.fullmatch(p) or len(p) > 170 or
                    ".." in p or p.startswith("build/") or p.startswith("dist/")):
                raise ValueError("Non-project path in " + code)
    return rows


def read_public(here, read):
    rows, patches = [], {}
    for base in SETS:
        raw = read(here / "catalog" / (base + ".json"), 150_000)
        if raw is None:
            continue
        rows.extend(validate(json.loads(raw)))
    validate(rows)
    paths = ["patches/" + name + ".patch" for name in PATCHES]
    paths.extend("review/" + name + ".patch" for name in EXPERIMENTS)
    for path in paths:
        diff = read(here.parents[1] / path, 32768)
        if diff and diff.startswith(b"--- "):
            patches[path] = diff.decode("utf-8")
    source = "review/simd/shuffle.h"
    data = read(here.parents[1] / source, 8192)
    if data and data.startswith(b"// This header belongs"):
        patches[source] = data.decode("utf-8")
    return {"rows": rows, "patches": patches}
