"""Shared C++ inputs for deterministic operation counts and separate timings."""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import shlex
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def sha(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


@dataclass(frozen=True)
class Unit:
    name: str
    source: Path
    flags: tuple = ("-std=c++20",)
    role: str = "project"

    def details(self):
        return dict(name=self.name, flags=list(self.flags), source=self.source.name,
                    sha256=sha(self.source), bytes=self.source.stat().st_size, role=self.role)


def synthetic(path, declarations, uses, *, namespace=True):
    """Hold the template work fixed while varying the number of unrelated names."""
    with path.open("w") as f:
        if namespace:
            print("namespace pool {", file=f)
        for i in range(declarations):
            print(f"struct d{i};", file=f)
        print("template<int I> struct tag { static constexpr int value = I; };", file=f)
        for i in range(uses):
            print(f"static_assert(tag<{i}>::value == {i});", file=f)
        if namespace:
            print("}", file=f)


def units(top, temp, *, qt=False):
    upstream = top / "upstream"
    ninja, = upstream.glob("ninja-build-*/src/build.cc")
    fmt, = upstream.glob("fmtlib-*/src/format.cc")
    yield Unit("empty", (temp / "empty.cc"), role="control")
    yield Unit("shadow", HERE / "shadow.cc", role="control")
    yield Unit("ninja", ninja, ("-std=c++17",))
    yield Unit("fmt", fmt, ("-std=c++20", "-I"+str(fmt.parents[1] / "include")))
    yield Unit("eigen", ROOT / "bench/eigen.cpp", ("-std=c++20", "-I/usr/include/eigen3"))
    if qt:
        src, = upstream.glob("qcustomplot-*/qcustomplot.cpp")
        includes = subprocess.check_output(["pkg-config", "--cflags", "Qt5Widgets", "Qt5PrintSupport"],
                                           text=True)
        yield Unit("qcustomplot", src, ("-std=c++17", "-fPIC", *shlex.split(includes)))
    for scope in ("namespace", "global"):
        for n in (0, 500, 2000, 6000):
            name = f"{scope}-{n}"
            path = temp / (name + ".cc")
            synthetic(path, n, 1024, namespace=scope == "namespace")
            yield Unit(name, path, role="scaling")
    for n in (256, 512, 1024, 2048, 4096):
        name = f"both-{n}"
        path = temp / (name + ".cc")
        synthetic(path, n, n)
        yield Unit(name, path, role="scaling")


def select(top, temp, *, qt=False, cases=None):
    (temp / "empty.cc").write_text("\n")
    corpus = list(units(top, temp, qt=qt))
    if not cases:
        return corpus
    wanted = set(cases)
    rows = [c for c in corpus if c.name in wanted or c.role in wanted]
    if wanted - {k for c in rows for k in (c.name, c.role)}:
        raise ValueError(f"Unknown case in {cases}")
    return rows
