#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Send one fixed fixture command's fingerprint to the benchmark controller."""
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    if sys.argv[-1].startswith(os.environ.get("FAMILY_ROOT", "\0")):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent/"resume"))
        from launch import identity, request

        signature = identity(os.getcwd(), sys.argv[1:])
        if signature in os.environ.get("FAMILY_COMMANDS", "").split(","):
            os.environ["RESUME_SOURCE"] = sys.argv[-1]
            os.environ["RESUME_COMMAND"] = signature
            if request(sys.argv[1:]):
                sys.exit(0)
    os.execv(sys.argv[1], sys.argv[1:])
