# SPDX-License-Identifier: GPL-3.0-or-later
"""Single, synchronous replay of direct.inspect on externally frozen inputs.

This module has no cache-entry lookup, output restoration or lifetime across
calls. It cannot make a mutable build tree stable. The caller owns that barrier.
"""
from dataclasses import dataclass
import errno
import os
from pathlib import Path
import stat
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
try:
    from store import canonical, dependencies, digest, identity, need
finally:
    sys.path.pop(0)


@dataclass(frozen=True)
class Request:
    names: tuple[bytes, ...]  # direct.queries result, in its original order
    dep: bytes


@dataclass(frozen=True)
class File:
    raw: str
    same_size: str | None
    timestamp: bool
    bom: bool
    contents: bytes | None


class _Batch:
    def __init__(self, header, counts):
        self.counts = counts
        self.paths = {}
        self.files = {}
        st = self.required(header)
        need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, "ambiguous selected file")
        self.target = st.st_dev, st.st_ino
        self.size = st.st_size

    def probe(self, path):
        # Preserve the precise byte spelling. No realpath, normpath or inode
        # shortcuts for searches that may have different outcomes.
        if path not in self.paths:
            if self.counts is not None:
                self.counts["stat"] += 1
            try:
                state = os.stat(path)
            except OSError as e:
                if e.errno not in (errno.ENOENT, errno.ENOTDIR):
                    raise
                if self.counts is not None:
                    self.counts["negative_stat"] += 1
                state = e.errno
            self.paths[path] = state
        return self.paths[path]

    def required(self, path):
        state = self.probe(os.fsencode(path))
        if type(state) is int:
            raise OSError(state, os.strerror(state), str(path))
        return state

    def file(self, path, st, key):
        if path in self.files:
            return self.files[path]
        need(st.st_size <= 64 << 20, "large input")
        with open(path, "rb") as f:
            data = f.read()
            need(len(data) == st.st_size and identity(os.fstat(f.fileno())) == identity(st),
                 "input changed during lookup")
        if self.counts is not None:
            self.counts.update(read=1, fstat=1, bytes=len(data))
        need(not any(x in data for x in (b".incbin", b".include ", b"pragma GCC dependency")),
             "additional input outside this test")
        raw = digest(data)
        bom = data.startswith(b"\xef\xbb\xbf")
        effective = None
        if len(data) - 3 * bom == self.size:
            effective = digest(data[3:]) if bom else raw
        info = File(raw, effective, b"__TIMESTAMP__" in data, bom,
                    data if key == self.target else None)
        self.files[path] = info
        return info

    def inspect(self, request):
        deps = dependencies(request.dep)
        main = self.required(deps[0])
        primary = main.st_dev, main.st_ino
        # These collections belong to one command, never to the whole batch.
        mapped, aliases, same_size = {}, [], set()
        selected = None
        for item in request.names:
            kind, path = item[:1], item[1:]
            try:
                st = self.probe(path)
            except OSError:
                raise ValueError("unsupported negative search") from None
            if type(st) is int:
                aliases.append(st)
                continue
            key = st.st_dev, st.st_ino
            base = (st.st_mode, st.st_uid, st.st_gid, *key)
            if kind == b"i":
                need(stat.S_ISDIR(st.st_mode), "include path is not a directory")
                aliases.append(base)
                continue
            need(kind == b"h" and stat.S_ISREG(st.st_mode), "PCH or non-regular input")
            if key not in mapped:
                info = self.file(path, st, key)
                if key == self.target:
                    need(not info.bom and not info.timestamp, "timestamp or BOM in selected input")
                    selected = info
                    mapped[key] = (*base, "selected")
                else:
                    if info.same_size is not None:
                        same_size.add(info.same_size)
                    if key == primary:
                        need(not info.timestamp, "timestamp in primary input")
                        mapped[key] = (*base, "main", info.raw)
                    else:
                        mapped[key] = (*base, st.st_mtime_ns, info.raw)
            aliases.append(mapped[key])
        need(selected is not None and selected.raw not in same_size,
             "missing or duplicate selected file")
        seen = set()
        for name in deps:
            st = self.required(name)
            seen.add((st.st_dev, st.st_ino))
        need(seen <= mapped.keys() and self.target in seen, "unobserved dependency")
        return selected.contents, digest(canonical(aliases)), self.target


def inspect_all(requests, header, *, frozen, share=True, counts=None):
    """Return results in request order or fail the whole call. No partial output."""
    need(frozen is True and type(requests) is tuple and requests, "frozen batch required")
    if share:
        state = _Batch(header, counts)
        return tuple(state.inspect(r) for r in requests)
    return tuple(_Batch(header, counts).inspect(r) for r in requests)
