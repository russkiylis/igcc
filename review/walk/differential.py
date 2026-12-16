#!/usr/bin/env python3
"""Focused RTTI and C++20 module differential for the two Debian frontends."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile

from build import limit, sha

DRIVER = Path("/usr/bin/g++-14")
RTTI = """#include <typeinfo>
struct __attribute__((visibility("hidden"))) Hidden { int n; };
struct __attribute__((visibility("default"))) Public { int n; };
struct Plain { int n; };
struct Derived : Plain { virtual ~Derived() = default; };
namespace { struct Local {}; }
template<class> using Drop = Plain;
template<class T> using Ref = const T&;
template<class T> __attribute__((noinline,used)) const std::type_info& tag() {
  return typeid(T);
}
using Sig = Public(Ref<Hidden>, Ref<Hidden>, Drop<Hidden>*);
int main() {
  Derived d;
  return tag<Hidden>() == tag<Public>() || tag<Plain>() != tag<Drop<Hidden>>()
      || tag<Local>() == tag<Plain>() || tag<Sig*>() == tag<Hidden*>()
      || typeid(d) != tag<Derived>();
}
"""
API = """export module walkvis;
export struct __attribute__((visibility("hidden"))) Secret { int n; };
export struct __attribute__((visibility("default"))) Public { int n; };
export template<class T> using Ref = const T&;
export template<class> using Drop = int;
export template<class T> struct Box { T t; };
export template<class T> __attribute__((noinline)) int value() { return 7; }
export int provider(Ref<Secret> s) { return s.n + value<Secret>(); }
"""
CLIENT = """import walkvis;
using Signature = Public(Ref<Secret>, Ref<Secret>, Drop<Secret>*);
int main() {
  Box<Secret> b{{5}};
  return provider(b.t) + value<Secret>() + value<Signature>() + value<Drop<Secret>>() != 33;
}
"""


def trial(folder, tmp, module, flags):
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": str(tmp), "TMPDIR": str(tmp),
           "COMPILER_PATH": str(folder), "SOURCE_DATE_EPOCH": "1760000000"}
    chosen = subprocess.check_output([DRIVER, "-print-prog-name=cc1plus"], env=env, text=True)
    if not (folder/"cc1plus").samefile(chosen.strip()):
        raise ValueError("Wrong frontend")
    digests = {}

    def run(name, args):
        p = subprocess.run(args, cwd=tmp, env=env, capture_output=True, timeout=60)
        if p.returncode:
            raise ValueError(f"{name} failed, exit {p.returncode}, {p.stderr.decode(errors='replace')}")
        digests[name+".stdout"] = sha256(p.stdout).hexdigest()
        digests[name+".stderr"] = sha256(p.stderr).hexdigest()

    sources = {"api": API, "client": CLIENT} if module else {"rtti": RTTI}
    for stem, src in sources.items():
        (tmp/(stem+".cc")).write_text(src)
        run(stem, [DRIVER, "-std=c++20", "-fPIC", "-frandom-seed=igcc",
                   "-fdiagnostics-color=never", "-O0", "-g", "-MD", *flags,
                   "-c", stem+".cc", "-o", stem+".o"])
        for ext in (".o", ".d"):
            digests[stem+ext] = sha(tmp/(stem+ext))
    run("link", [DRIVER, *(stem+".o" for stem in sources), "-o", "app"])
    run("run", ["./app"])
    if module:
        digests["cmi"] = sha(tmp/"gcm.cache/walkvis.gcm")
    return digests


def compare(base, candidate):
    files = [base/"cc1plus", candidate/"cc1plus"]
    if sha(files[0]) == sha(files[1]):
        raise ValueError("Expected two different frontends")
    results = dict(driver=sha(DRIVER), frontends=list(map(sha, files)), script=sha(Path(__file__)), trials=[])
    with tempfile.TemporaryDirectory(prefix="walk-extra-", dir=candidate.parent) as root:
        for module in (False, True):
            for ms in (False, True):
                flags = ["-fmodules-ts"] if module else []
                flags.append("-fvisibility-ms-compat" if ms else "-fvisibility-inlines-hidden")
                outputs = []
                # Recreate the very same empty directory, including the CMI cache.
                for folder in (base, candidate):
                    tmp = Path(root)/"run"
                    tmp.mkdir()
                    outputs.append(trial(folder, tmp, module, flags))
                    tmp.rename(Path(root)/str(len(results["trials"])*2+len(outputs)))
                a, b = outputs
                if a != b:
                    raise ValueError(f"Different {flags}: {[key for key in a if a[key] != b[key]]}")
                results["trials"].append(dict(flags=flags, matched=a))
    return results


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    limit()
    print(json.dumps(compare(args.base.resolve(strict=True), args.candidate.resolve(strict=True)), indent=2))
