#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""One direct inspection on stable inputs. No persistent or cross-command state."""
import ctypes
import errno
import os
from pathlib import Path
import stat
import subprocess
import sys
from types import FunctionType

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
try:
    import direct
    from store import canonical, dependencies, digest, identity, need
finally:
    sys.path.pop(0)


def build(folder, cc="cc"):
    output = folder.resolve() / "scan.so"
    need(not output.exists() and not output.is_symlink(), "need a new private scan library")
    flags = ["-O3", "-std=c11", "-pedantic", "-Wall", "-Wextra", "-Werror", "-fPIC",
             "-dynamiclib" if sys.platform == "darwin" else "-shared"]
    subprocess.run([cc, *flags, str(HERE/"scan.c"), "-o", str(output)], check=True,
                   env=dict(os.environ, TMPDIR=str(folder.resolve())))
    fn = ctypes.CDLL(str(output)).unsupported
    fn.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
    fn.restype = ctypes.c_int
    return fn


def bind(function, check):
    # Keep all reference checks and storage logic, replacing one call site.
    return FunctionType(function.__code__, dict(vars(direct), inspect=check))


def inspector(scan, *, frozen):
    need(frozen is True, "frozen input tree required")

    def inspect(names, dep, header):
        selected = header.stat()
        target = selected.st_dev, selected.st_ino
        need(stat.S_ISREG(selected.st_mode) and selected.st_nlink == 1, "ambiguous selected file")
        deps = dependencies(dep)
        main = deps[0].stat()
        primary = main.st_dev, main.st_ino
        # A successful header observation is valid only at this exact byte
        # spelling and during this inspection. Never share negative searches.
        observed, mapped = {}, {}
        aliases, same_size = [], set()
        for item in names:
            kind, path = item[:1], item[1:]
            try:
                st = os.stat(path)
            except OSError as error:
                need(error.errno in (errno.ENOENT, errno.ENOTDIR), "unsupported negative search")
                aliases.append(error.errno)
                continue
            key = st.st_dev, st.st_ino
            base = (st.st_mode, st.st_uid, st.st_gid, *key)
            if kind == b"i":
                need(stat.S_ISDIR(st.st_mode), "include path is not a directory")
                aliases.append(base)
                continue
            need(kind == b"h" and stat.S_ISREG(st.st_mode), "PCH or non-regular input")
            if key not in mapped:
                need(st.st_size <= 64 << 20, "large input")
                with open(path, "rb", buffering=0) as stream:
                    data = stream.read()
                    need(len(data) == st.st_size and identity(os.fstat(stream.fileno())) == identity(st),
                         "input changed during lookup")
                need(scan(data, len(data)) == 0, "additional input outside this test")
                if key == target:
                    need(b"__TIMESTAMP__" not in data and not data.startswith(b"\xef\xbb\xbf"),
                         "timestamp or BOM in selected input")
                    actual = data
                    mapped[key] = (*base, "selected")
                else:
                    raw = digest(data)
                    # GCC's once-only comparison ignores a UTF-8 BOM. Preserve
                    # the unmodified file digest in the actual fingerprint.
                    effective = data.removeprefix(b"\xef\xbb\xbf")
                    if len(effective) == selected.st_size:
                        same_size.add(raw if effective is data else digest(effective))
                    if key == primary:
                        need(b"__TIMESTAMP__" not in data, "timestamp in primary input")
                        mapped[key] = (*base, "main", raw)
                    else:
                        mapped[key] = (*base, st.st_mtime_ns, raw)
            observed[path] = key
            aliases.append(mapped[key])
        need(target in mapped and digest(actual) not in same_size, "missing or duplicate selected file")
        seen = set()
        for name in deps:
            key = observed.get(os.fsencode(name))
            if key is None:
                # A depfile can use a different spelling or another symlink.
                st = name.stat()
                key = st.st_dev, st.st_ino
            seen.add(key)
        need(seen <= mapped.keys() and target in seen, "unobserved dependency")
        return actual, digest(canonical(aliases)), target

    return inspect
