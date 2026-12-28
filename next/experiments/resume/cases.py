# SPDX-License-Identifier: GPL-3.0-or-later
"""Real edits to private copies of locked Qt 6.8.2 sources plus small controls."""
from pathlib import Path
import sys

from driver import Job, require, digest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/"bench/github"))
import quick

ARCHIVE = "8f462c9d575128205428b5ef922c816bf20774ea8a8b03ba176ab93ea3e33ee0"
# Cut after this many lines. At the one-based target line, replace just
# the selected literal. No parsed token, generated assembly or object is edited.
EDITS = {
    "core": (12, 74, b'"nan"', b'"nan-%d"'),
    "metatype": (60, 202, b"typedef alias", b"typedef alias [edit %d]"),
    "qml": (17, 373, b"readonly container", b"read-only container %d"),
    "quick": (4, 255, b"backing texture", b"backing texture %d"),
    "qml-test": (22, 941, b"1000", b"10%02d"),
    "qmlcache": (17, 1002, b'QQmlEasingEnums::Type"', b'QQmlEasingEnums::Type%d"'),
}
SKIP = {"resources": "no header prefix", "moc": "includes only, no body"}

INCLUDES = b"""#include <array>
#include <string>
#include <tuple>
#include <type_traits>
#include <vector>
#include <algorithm>
#include <optional>
#include <variant>
#include <memory>
"""
BODY = b"""
namespace demo {
class Filter {
    struct Impl {
        std::variant<int, std::string> bias;
        std::optional<int> map(int x) const {
            auto v = std::visit([](auto const& y) -> int {
                if constexpr (std::is_same_v<std::decay_t<decltype(y)>, int>) return y;
                else return int(y.size());
            }, bias);
            if (x < 0) return {};
            return x * @gain@ + v;
        }
    };
    std::unique_ptr<Impl> impl;
public:
    Filter() : impl(std::make_unique<Impl>(Impl{3})) {}
    int operator()(int x) const { return impl->map(x).value_or(-1); }
};
}
int main() { demo::Filter f; return f(2); }
"""


def cpp(root, flags=None):
    job = Job(root, root/"edit.cpp", root, flags or ["-std=c++20", "-Og"], len(INCLUDES))

    def version(i):
        return INCLUDES + BODY.replace(b"@gain@", str(7 + i).encode())

    return job, version


def qt(root, archive, selection):
    require(quick.digest(archive) == ARCHIVE, "unrecognized Qt archive")
    quick.unpack(archive, root)
    db = quick.BASE/"plans/real-gcc/compile_commands.json"
    manifest = quick.workload()
    require({c["id"] for c in manifest["cases"]} == EDITS.keys() | SKIP.keys(), "selection")
    for case, options, source in quick.compiler_rows(manifest, db):
        name = case["id"]
        if name in SKIP or name not in selection:
            continue
        path = Path(source.replace(quick.ORIGINAL, str(root)))
        lines = path.read_bytes().splitlines(keepends=True)
        count, line, old, replacement = EDITS[name]
        cut = sum(map(len, lines[:count]))
        require(lines[line - 1].count(old) == 1 and line > count, name)
        job = Job(root/"real-gcc", path, root, quick.rebase_flags(options, root), cut)

        def version(i, lines=lines, line=line, old=old, replacement=replacement):
            edited = lines[:]
            if i:
                edited[line - 1] = lines[line - 1].replace(old, replacement % i)
            return b"".join(edited)

        require(version(0) == path.read_bytes()
                and version(0)[:cut] == version(1)[:cut] and digest(version(1)) != digest(version(2)),
                name)
        yield name, job, version


def inputs(root, selection, archive=None):
    if "cpp" in selection:
        yield "cpp", *cpp(root)
    if EDITS.keys() & set(selection):
        require(archive is not None, "need --archive")
        yield from qt(root, archive, selection)
