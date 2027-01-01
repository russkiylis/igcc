#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep a bounded prefix of varasm events in the parser, open files only at child exit."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
VARASM = HERE.parents[2]/"varasm"
sys.path.insert(0, str(VARASM))
import generate

ORIGINAL = "d83893f3a4dec033738da920ebfb95914e86b0e89bea83b125d1b47805a1c9c7"


def transform():
    raw = (VARASM/"events.inc").read_bytes()
    if sha256(raw).hexdigest() != ORIGINAL:
        raise ValueError("different trace implementation")
    code = raw.decode()
    code = code.replace("static unsigned buffer[512][6];",
                        "static bool armed;\nstatic unsigned buffer[limit][6];")
    begin = code.index("static void\nfinish ()")
    end = code.index("static void\nevent (")
    # A forked worker has a private copy of the prefix. Only the worker with
    # the explicit 'A' token writes a witness. Neither B nor C opens that file.
    code = code[:begin] + """static void
finish ()
{
  int saved = errno;
  const char *path = getenv ("IGCC_VARASM_LOG");
  const char *marker = getenv ("IGCC_VARASM_FIRST");
  if (!path || !marker || *path != '/' || *marker != '/')
    _exit (125);
  int token = open (marker, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
  if (token < 0 && errno == ENOENT)
    {
      errno = saved;
      return;
    }
  char request[2];
  if (token < 0 || read (token, request, 2) != 1 || request[0] != 'A' || close (token))
    _exit (125);
  fd = open (path, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
  if (fd < 0)
    _exit (125);
  const unsigned head[6] = {0x31524156u, 1, sizeof (buffer[0]), limit, 0, 0};
  const unsigned end[6] = {0x444e4556u, count, labels, check, full, 0};
  put (head, sizeof (head));
  put (buffer, used * sizeof (buffer[0]));
  put (end, sizeof (end));
  if (close (fd))
    _exit (125);
  fd = -1;
  errno = saved;
}

static void
start ()
{
  int saved = errno;
  if (getenv ("IGCC_VARASM_LOG"))
    {
      if (armed || !getenv ("IGCC_VARASM_FIRST") || atexit (finish))
        _exit (125);
      armed = true;
    }
  errno = saved;
}

""" + code[end:]
    begin = code.index("  if (used == 512)")
    end = code.index("  errno = saved;", begin)
    code = code[:begin]+code[end:]
    return code.replace("if (igcc_va::fd >= 0)", "if (igcc_va::armed)").encode()


def render(root):
    data = generate.render(root)
    original = (VARASM/"events.inc").read_bytes()
    if data.count(original) != 1:
        raise ValueError("missing tracer")
    return data.replace(original, transform())


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("out", type=Path)
    a = cli.parse_args()
    payload = render(a.root)
    with a.out.open("xb") as stream:
        stream.write(payload)
