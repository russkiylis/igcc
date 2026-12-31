# SPDX-License-Identifier: GPL-3.0-or-later
"""A frozen experiment, not a cache. Group validation may only remove eligible commands."""
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import shlex
import shutil
from struct import pack
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"featureindex"))
from precompute import canonical,need,packed

MAGIC = b"igcc-input-groups-1\0"
MAXIMUM = 16<<20
ENV = dict(PATH="/usr/bin:/bin",LC_ALL="C")


def sha(raw):
    return sha256(raw).digest()


def envelope(packets,binding):
    need(len(binding)==32 and 0<len(packets)<=32768,"invalid batch")
    chunks = [MAGIC,binding,pack(">I",len(packets))]
    size = sum(map(len,chunks))+32
    for block in packets:
        size += 4+len(block)
        need(size<=MAXIMUM,"oversize request")
        chunks.extend([pack(">I",len(block)),block])
    raw = b"".join(chunks)
    return raw+sha(raw)


@dataclass(frozen=True)
class Layout:
    request: bytes
    roles: tuple
    all_slots: int

    def parse(self,raw):
        need(type(raw) is bytes and len(raw)==32*(len(self.roles)+2) and raw[:32]==self.request[-32:] and
             raw[-32:]==sha(raw[:-32]),"invalid response")
        return tuple(raw[i:i+32] for i in range(32,len(raw)-32,32))

    def remaining(self,before,after,candidates,*,frozen=False):
        if (frozen is not True or type(candidates) is not int or
                not 0<candidates<=self.all_slots):
            return 0
        try:
            initial,final = self.parse(before),self.parse(after)
        except (ValueError,TypeError):
            return 0
        for (owners,_),old,new in zip(self.roles,initial,final,strict=True):
            if old!=new:
                candidates &= ~owners
        return candidates


def layout(header,owners,timestamps,commands):
    """Group by precise observation set and the commands using this path as a header."""
    need(type(commands) is int and 1<=commands<=65536 and set(timestamps)<=set(owners)
         and 1<len(owners)<=262145,"unsupported layout")
    all_slots = (1<<commands)-1
    selected = os.fsencode(header)
    need(owners.get(selected)==all_slots,"incomplete selected coverage")
    groups = {}
    for path,mask in owners.items():
        watched = timestamps.get(path,0)
        need(type(mask) is int and 0<mask<=all_slots and type(watched) is int and watched>=0
             and not watched&~mask,"bad mask")
        if path!=selected:
            groups.setdefault((mask,watched),[]).append(path)
    roles = tuple(sorted(groups))
    binding = sha(canonical([commands,[[format(m,"x"),format(t,"x")] for m,t in roles]]))
    packets = [packed(header,[selected,*groups[role]]) for role in roles]
    return Layout(envelope(packets,binding),roles,all_slots)


def run(binary,plan):
    result = subprocess.run([binary],input=plan.request,env=ENV,capture_output=True,timeout=30)
    need(result.returncode==0 and not result.stderr,"invalid helper status")
    plan.parse(result.stdout)
    return result.stdout


def build(root):
    libs = ["-lcrypto"]
    if shutil.which("pkg-config"):
        result = subprocess.run(["pkg-config","--cflags","--libs","libcrypto"],text=True,capture_output=True)
        if result.returncode==0:
            libs = shlex.split(result.stdout)
    flags = ["-std=c++17","-O3","-Wall","-Wextra","-Werror"]
    def compile_one(path):
        binary = root/path.stem
        subprocess.run([*shlex.split(os.environ.get("CXX","c++")),*flags,str(path),"-o",str(binary),*libs],
                       check=True,timeout=60)
        return binary
    return compile_one(HERE.parents[1]/"featureindex/inputs.cc"),compile_one(HERE/"groups.cc")
