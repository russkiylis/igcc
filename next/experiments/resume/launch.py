#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""CMake launcher for the fixed benchmark. All other commands use g++ directly."""
import os
import sys


def identity(cwd, argv):
    from hashlib import sha256
    return sha256(b"\0".join(map(os.fsencode, [cwd, *argv]))).hexdigest()


def request(args):
    if args[-1] != os.getenv("RESUME_SOURCE"):
        return False
    signature = identity(os.getcwd(), args)
    if signature != os.getenv("RESUME_COMMAND"):
        return False
    import socket
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as pipe:
        pipe.settimeout(240)
        pipe.connect(os.environ["RESUME_PIPE"])
        pipe.sendall(signature.encode("ascii"))
        reply = pipe.recv(1)
    if reply not in (b"c", b"d"):
        raise RuntimeError("lost session")
    return reply == b"c"


if __name__ == "__main__":
    if not request(sys.argv[1:]):
        os.execv(sys.argv[1], sys.argv[1:])
