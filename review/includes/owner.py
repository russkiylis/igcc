#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the path ownership patch in a real, standalone Darwin libcpp reader."""
from pathlib import Path
from argparse import ArgumentParser
import os
import subprocess
import tempfile
from native import HERE, BASE, CONFIG, CPP, C, LEX, digest, require


def replace_once(source, old, new):
    require(source.count(old) == 1, old)
    return source.replace(old, new)


def test(source, root):
    lib = source / "libcpp"
    original = (lib/"files.cc").read_bytes()
    require(digest(original) == BASE and digest((lib/"lex.cc").read_bytes()) == LEX, "GCC inputs")
    (root/"libcpp").mkdir()
    path = root/"libcpp/files.cc"
    path.write_bytes(original)
    def run(*args):
        subprocess.run(args, cwd=root, check=True)
    run("patch", "-p1", "-F0", "-i", HERE/"path-owner.patch")
    patched = path.read_text()
    require(digest(path.read_bytes()) == "9f65f3fdcbf8f078439d5d1ee103aeabe138ddcf3fca099d084798a6601e6c2f",
            "unexpected patched source")
    # Count temporary negative paths and the two distinct ownership cases.
    counted = replace_once(patched, "/* Only the obstack", 'fprintf (stderr, "temp\\n"); /* Only the obstack')
    counted = replace_once(counted, "if (file->path != file->name)",
                           'fprintf (stderr, file->path == file->name ? "shared\\n" : "separate\\n");\n'
                           '  if (file->path != file->name)')
    (root/"counted.cc").write_text(counted)
    client = (HERE/"probe.cc").read_text()
    client = replace_once(client, 'inc2[] = "inc2"', 'inc2[] = "inc"')
    client = replace_once(client, "line_maps table = {};", """
  auto opened = [] {
    int count = 0;
    for (int i = 0; i < 256; ++i)
      if (fcntl (i, F_GETFD) != -1)
        ++count;
    return count;
  };
  const int before = opened ();
  line_maps table = {};""")
    client = replace_once(client, "// Exit immediately. This is not a test of cpp_destroy or reader reuse.",
                          """
  if (getenv ("CLEAR"))
    {
      cpp_clear_file_cache (r);
      FILE *created = fopen ("inc/absent0.h", "wx");
      if (!created || fclose (created) != 0)
        return 13;
      const char *found = _cpp_find_header_unit (r, "absent0.h", true, 0);
      if (!found || strcmp (found, "inc/absent0.h") || remove (found))
        return 14;
    }
  cpp_destroy (r);
  if (before != opened ())
    return 15;""")
    (root/"client.cc").write_text(client)
    (root/"config.h").write_text(CONFIG)
    (root/"localedir.h").write_text('#define LOCALEDIR ""\n')
    flags = ["-I.", "-I"+str(source/"include"), "-I"+str(lib/"include"), "-I"+str(lib),
             "-O1", "-Wno-deprecated-declarations", "-Wno-format-security",
             "-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
    shared = ["lex", *(x for x in CPP.split() if x != "files")]
    run("clang", "-std=gnu17", "-DHAVE_CONFIG_H", *flags, "-c",
        *(source/"libiberty"/(x+".c") for x in C.split()))
    run("clang++", "-std=gnu++17", *flags, "-c", "client.cc", "counted.cc", path,
        *(lib/(x+".cc") for x in shared))
    for version in ("counted", "files"):
        run("clang++", *flags, "-o", version, version+".o", "client.o",
            *(x+".o" for x in shared+C.split()))
    (root/"inc").mkdir()
    (root/"inc/present.h").write_text("#define VALUE 7\n")
    for name in ("test.c", "test.cc"):
        for n in (1, 512):
            missing = "".join(f"#if __has_include(<absent{i}.h>)\n#error unexpected\n#endif\n" for i in range(n))
            (root/name).write_text(missing+'#include <present.h>\n#if VALUE != 7\n#error wrong\n#endif\n')
            for clear in (False, True):
                env = {k: v for k, v in os.environ.items() if k not in ("CLEAR", "IGCC_TEST_HEADER_API")}
                if clear:
                    env["CLEAR"] = "1"
                for version in ("counted", "files"):
                    p = subprocess.run([root/version, name], env=env, cwd=root, capture_output=True, timeout=20)
                    require(p.returncode == 0 and not p.stdout, (p.returncode, p.stderr[-1200:]))
                    lines = p.stderr.decode().splitlines()
                    expected = ["temp"]*n + ["shared"]*n + ["separate"]*(2 + clear) if version == "counted" else []
                    require(sorted(lines) == sorted(expected), (name, n, lines[:10]))
    print("16 runs passed. C17 and C++17, with and without clearing the file cache.", digest(path.read_bytes()))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    with tempfile.TemporaryDirectory() as tmp:
        test(parser.parse_args().source.resolve(strict=True), Path(tmp))
