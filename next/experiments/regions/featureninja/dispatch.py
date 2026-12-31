# SPDX-License-Identifier: GPL-3.0-or-later
"""Short-lived launcher endpoint. Only an actual Ninja request can start a job."""
from contextlib import contextmanager
import os
from pathlib import Path
import socket
import socketserver
import struct
import threading

from ninja_graph import depfile, j, m, need, read


class Endpoint(socketserver.ThreadingUnixStreamServer):
    request_queue_size = 32


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        step = self.server.step
        try:
            sock = self.request
            sock.settimeout(30)
            _,uid,_ = struct.unpack("3i",sock.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
            need(uid==os.geteuid(),"different launcher user")
            reply = step.serve(sock.recv(32,socket.MSG_WAITALL))
            # Only an explicit refusal before touching outputs may delegate
            # to the original command. Exceptions must never trigger a retry.
            need(reply is None or reply is False,"unexpected launcher response")
            sock.sendall(b"D" if reply is False else b"C")
        except Exception as exc:
            # No fallback while there may be a partial output. Closing without
            # a success byte makes the existing C launcher fail the edge.
            step.errors.append(exc)


@contextmanager
def endpoint(step):
    path = Path.cwd()/"session.sock"
    need(len(os.fsencode(path))<108 and not path.exists() and not path.is_symlink(),"socket path")
    with Endpoint(str(path),Handler) as server:
        server.step = step
        task = threading.Thread(target=server.serve_forever,args=(.01,))
        try:
            task.start()
            yield dict(step.test.tool.env,IGCC_LAB_SESSION=str(path))
        finally:
            server.shutdown()
            task.join()
            path.unlink()
            if step.errors:
                raise step.errors[0]
    step.finish()


class Dispatch:
    def __init__(self,test,store,*,cache=None,hits=None):
        self.test,self.store,self.cache = test,store,cache
        self.hits = hits or {}
        self.lock = threading.Lock()
        self.pins,self.rules = {},{}
        self.errors,self.seen = [],set()
        j.LOG.mkdir(mode=0o700)

    def serve(self,key):
        src = self.test.keys.get(key)
        with self.lock:
            need(src and src not in self.seen,"unexpected or duplicate launcher request")
            self.seen.add(src)
        obj = self.test.outputs[src]
        dep = depfile(obj)
        for path in (obj,dep):
            need(path.resolve()==path.absolute(),"aliased output")
            if path.exists():
                need(self.cache is not None and path.is_file() and path.stat().st_nlink==1,
                     "occupied output")
                path.unlink()
        if src in self.hits:
            image,raw = self.hits[src]
            data = self.cache.get(image)
            listing = self.test.target(src,raw,restore=True)
            with obj.open("xb") as stream:
                stream.write(data)
            with dep.open("xb") as stream:
                stream.write(listing)
            return
        j.compile_one(self.test,src,True)
        data = read(obj,512<<20)[0]
        listing = self.test.target(src,read(dep)[0],restore=False)
        # Only the legacy publication API uses fixed log names. Keep its
        # filesystem changes and all content-addressed inserts single-writer.
        with self.lock:
            moved = []
            try:
                for name in j.native.LOGS:
                    path = Path(name)
                    need(not path.exists() and not path.is_symlink(), "occupied serial log")
                    j.stage(src,name).rename(path)
                    moved.append(path)
                pin,proof = self.store.publish(self.test,src,(0,b"",data,listing),self.cache is None)
            finally:
                for path in moved:
                    path.unlink()
            self.pins[m.slots.action(self.test,src)] = pin
            self.rules[src.name] = proof["rule"]

    def finish(self):
        if self.errors:
            raise self.errors[0]
        need(self.seen==set(self.test.outputs) and
             set(self.rules)=={s.name for s in self.seen if s not in self.hits},
             "incomplete launcher coverage")
        j.LOG.rmdir()
