#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Return a short libcpp macro buffer to an empty reader pool instead of freeing it."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIN = "c3742009c5993d4fc8f0e99321456dab00cf2e2dde30c7c93a1f8ce71a779c76"


def generate(path):
    data = path.read_bytes()
    if sha256(data).hexdigest() != PIN:
        raise ValueError("expected unmodified GCC 16.2 libcpp/macro.cc")
    src = data.decode()
    replacements = (
        ("typedef struct macro_arg macro_arg;", (HERE/"buffers.inc").read_text()+"\ntypedef struct macro_arg macro_arg;"),
        ("delete_macro_args (_cpp_buff*,", "delete_macro_args (cpp_reader*, _cpp_buff*,"),
        ("delete_macro_args (buff, num_args);", "delete_macro_args (pfile, buff, num_args);"),
        ("delete_macro_args (_cpp_buff *buff,", "delete_macro_args (cpp_reader *pfile, _cpp_buff *buff,"),
        ("  _cpp_free_buff (buff);", "  igcc_dispose (pfile, buff, igcc_args);"),
        ("      _cpp_free_buff (context->buff);", "      igcc_dispose (pfile, context->buff, igcc_context);"))
    for before, after in replacements:
        if src.count(before) != 1:
            raise ValueError(before)
        src = src.replace(before, after)
    return src.encode()


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    transformed = generate(args.source/"libcpp/macro.cc")
    with args.output.open("xb") as f:
        f.write(transformed)
