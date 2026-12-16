"""Reproducible inputs for rebuild studies, with an independent numeric oracle."""
from pathlib import Path
from functools import lru_cache
import hashlib
import re
import shutil


HERE = Path(__file__).resolve().parent


@lru_cache
def template(name):
    return (HERE/"qt"/name).read_text()


def fill(name, **kw):
    text = template(name)
    for k, v in kw.items():
        text = text.replace("@"+k.upper()+"@", str(v))
    if re.search(r"@[A-Z]+@", text):
        raise ValueError("unexpanded variable in "+name)
    return text


def digest_tree(directory):
    h = hashlib.sha256()
    for f in sorted(directory.iterdir()):
        if f.is_file():
            h.update(f.name.encode()+b"\0"+hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


SCALE_CMAKE = """cmake_minimum_required(VERSION 3.20)
project(igcc_scale LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
file(GLOB channels "${CMAKE_CURRENT_SOURCE_DIR}/channel*.cpp")
list(SORT channels)
add_executable(edit main.cpp ${channels})
if(EDIT_BATCH GREATER 1)
    set_source_files_properties(main.cpp PROPERTIES SKIP_UNITY_BUILD_INCLUSION ON)
    set_target_properties(edit PROPERTIES UNITY_BUILD ON UNITY_BUILD_BATCH_SIZE "${EDIT_BATCH}")
endif()
"""


class Project:
    def __init__(self, root, kind, units):
        if kind not in ("scale", "qt") or units < 9 or units > 100000:
            raise ValueError("expected 9..100000 translation units")
        self.kind = kind
        self.path = root
        self.n = units-1  # the final translation unit is the executable entry point
        self.group = min(100, self.n//4) if kind == "scale" else self.n//4
        self.local = self.group + 1
        self.spread = tuple((self.n*i)//min(self.n//2, 37 if kind == "scale" else 4)
                            for i in range(min(self.n//2, 37 if kind == "scale" else 4)))
        self.leaves = [0]*self.n
        self.local_revision = 0
        self.pipeline_revision = 0
        self.previous = None

    def write(self, name, body):
        (self.path/name).write_text(body)
        return name

    def source(self, i):
        n, group, revision = f"{i:05}", i//self.group, self.leaves[i]
        if self.kind == "qt":
            value = (i%23)+2
            key = str(value) if i%2 == 0 else 'QStringLiteral("'+str(value)+'")'
            text = fill("channel.cpp.in", n=i, id=n, group=group, r=i%100+10, key=key,
                        bias=3+revision, gain=i%5+1, shift=9+revision, post=7+3*revision)
        else:
            text = f'''#include "local{group}.hpp"
unsigned fn_{i}(unsigned x) noexcept {{
    const auto v = scale<{i%7+1}>(x + {revision}u);
    return v + group_{group}::offset + {i+3*revision}u;
}}
'''
        return self.write("channel"+n+".cpp", text)

    def header(self, group):
        value = group+11+(self.local_revision if group == 1 else 0)
        text = "#pragma once\n"
        if self.kind == "scale":
            text += '#include "pipeline.hpp"\n'
        return self.write(f"local{group}.hpp", text+
                          f"namespace group_{group} {{ inline constexpr int offset = {value}; }}\n")

    def pipeline(self):
        if self.kind == "qt":
            text = fill("pipeline.hpp.in", **{"global": self.pipeline_revision})
        else:
            text = ("#pragma once\n#include <cstdint>\n"
                    "template<unsigned Scale> constexpr std::uint32_t scale(std::uint32_t x) {\n"
                    f"    return (x + 7u)*Scale + {self.pipeline_revision}u;\n}}\n")
        return self.write("pipeline.hpp", text)

    def create(self):
        self.path.mkdir(parents=True, exist_ok=False)
        if self.kind == "qt":
            for f in ("stable.hpp", "CMakeLists.txt", "main.cpp", "worker.hpp"):
                shutil.copyfile(HERE/"qt"/f, self.path/f)
            self.write("interfaces.inc", "".join(f'#include "channel{i:05}.hpp"\n' for i in range(self.n)))
            self.write("steps.inc", "".join(
                f"    sum += {i+1}ULL * channel_{i}::Channel().run(sample);\n" for i in range(self.n)))
        else:
            self.write("CMakeLists.txt", SCALE_CMAKE)
            self.write("main.cpp", "#include <cstdio>\n" +
                       "".join(f"unsigned fn_{i}(unsigned) noexcept;\n" for i in range(self.n))+
                       "using Work = unsigned (*)(unsigned) noexcept;\nstatic Work calls[] = {\n"+
                       "".join(f"    fn_{i},\n" for i in range(self.n))+
                       "};\nint main() { unsigned long long sum = 0, k = 0;\n"
                       "for (auto call : calls) sum += (++k) * call(17);\n"
                       'std::printf("%llu\\n", sum); return 0; }\n')
        self.pipeline()
        for i in range(self.n):
            if i % self.group == 0:
                self.header(i//self.group)
            if self.kind == "qt":
                self.write(f"channel{i:05}.hpp", fill("channel.hpp.in", n=i))
            self.source(i)
        return digest_tree(self.path)

    def edit(self, action, serial):
        if serial < 1:
            raise ValueError("nonpositive revision")
        if action == "local":
            self.previous = self.leaves[self.local]
            self.leaves[self.local] = serial
            return [self.source(self.local)], (self.local,)
        if action == "undo":
            if self.previous is None:
                raise ValueError("undo without local edit")
            self.leaves[self.local] = self.previous
            self.previous = None
            return [self.source(self.local)], (self.local,)
        if action == "spread":
            for i in self.spread:
                self.leaves[i] = serial
            return [self.source(i) for i in self.spread], self.spread
        if action == "private":
            self.local_revision = serial
            return [self.header(1)], range(self.group, 2*self.group)
        if action == "public":
            self.pipeline_revision = serial
            return [self.pipeline()], range(self.n)
        if action in ("initial", "clean", "warm", "idle"):
            return [], ()
        raise ValueError(action)

    def expected(self):
        total = 0
        for i, rev in enumerate(self.leaves):
            group = i//self.group
            base = group+11+self.pipeline_revision+(self.local_revision if group == 1 else 0)
            if self.kind == "scale":
                value = (24+rev)*(i%7+1) + i + 3*rev
            else:
                row = 17 + (i%100+10) + 7 + (3+rev)*3
                value = (row+i%23+2)*(i%5+1) + 16+4*rev
            total += (i+1)*(value+base)
        return total % (1 << 64)
