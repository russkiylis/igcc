#!/usr/bin/env python3
"""Local Debian benchmark journal. No system writes, package installation or automatic deletion."""
import argparse
from contextlib import contextmanager
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import pwd
import re
import shutil
import stat
import subprocess
import sys

PROFILE = ("usr/bin/gcc", "usr/bin/g++", "usr/bin/ld", "usr/bin/mold", "usr/bin/ccache",
           "usr/bin/igcc", "usr/bin/ig++")
LABEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}")
ISOLATED = {
    "HOME": "home", "TMPDIR": "tmp", "TEMP": "tmp", "TMP": "tmp",
    "XDG_CACHE_HOME": "cache", "XDG_CONFIG_HOME": "config", "XDG_DATA_HOME": "data",
    "XDG_STATE_HOME": "state", "XDG_RUNTIME_DIR": "runtime", "CCACHE_DIR": "cache/ccache",
    "CCACHE_TEMPDIR": "tmp/ccache", "PYTHONPYCACHEPREFIX": "cache/python",
    "PIP_CACHE_DIR": "cache/pip", "CARGO_HOME": "cache/cargo", "RUSTUP_HOME": "cache/rustup",
    "GNUPGHOME": "config/gnupg", "GOCACHE": "cache/go", "GOPATH": "data/go",
}


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def difference(before, after):
    return {k: dict(before=before.get(k), after=after.get(k))
            for k in sorted(before.keys() | after.keys()) if before.get(k) != after.get(k)}


def executable(path):
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for data in iter(lambda: stream.read(1024*1024), b""):
            h.update(data)
    st = path.stat()
    return dict(target=str(path.resolve()), sha256=h.hexdigest(), mode=stat.S_IMODE(st.st_mode),
                uid=st.st_uid, gid=st.st_gid)


def inventory(env):
    def output(*cmd):
        return subprocess.check_output(cmd, env=env, text=True).strip()

    packages = output("dpkg-query", "-W", "--showformat=" + r"${binary:Package}\t${Version}\t${Status}\n")
    manual, held = (set(output("apt-mark", mode).splitlines()) for mode in ("showmanual", "showhold"))
    records = {}
    for line in packages.splitlines():
        name, version, status = line.split("\t")
        records["pkg/"+name] = [version, status]
    for label, group in (("manual", manual), ("hold", held)):
        for name in group:
            records[label+"/"+name] = True
    for name in PROFILE:
        records["tool/"+name] = executable(Path("/")/name)
    return records


def save(path, obj):
    with path.open("x") as stream:
        json.dump(obj, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def read(path):
    return json.loads(path.read_text())


def journal(root, event, **kwargs):
    with (root/"journal.jsonl").open("a") as stream:
        stream.write(json.dumps(dict(utc=now(), action=event, **kwargs), ensure_ascii=False)+"\n")
        stream.flush()
        os.fsync(stream.fileno())


def user_directory(base, label, create=False):
    if not LABEL.fullmatch(label):
        raise ValueError("use a simple session name")
    root = base/"igcc-lab"/label
    for path in (root.parent, root):
        if create and (path == root or not path.exists()):
            path.mkdir(mode=0o700)
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("expected an owned, private directory without symlinks: "+str(path))
    return root


def isolated(root):
    env = dict(LC_ALL="C", LANG="C", PATH="/usr/bin:/bin", CCACHE_CONFIGPATH="/dev/null",
               USER=pwd.getpwuid(os.getuid()).pw_name)
    for key, leaf in ISOLATED.items():
        path = root/leaf
        path.mkdir(parents=True, exist_ok=True)
        if path.resolve() != path or path.stat().st_uid != os.getuid():
            raise ValueError("invalid private directory: "+str(path))
        env[key] = str(path)
    return env


@contextmanager
def locked(root):
    with (root/"lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def init(root, env):
    (root/"work").mkdir()
    save(root/"before.json", inventory(env))
    save(root/"host.json", dict(system=platform.system(), kernel=platform.release(),
                                machine=platform.machine(), cpus=os.cpu_count(),
                                dpkg=subprocess.check_output(["dpkg", "--print-architecture"],
                                                             text=True, env=env).strip(),
                                release=Path("/etc/debian_version").read_text().strip(),
                                memory=os.sysconf("SC_PHYS_PAGES")*os.sysconf("SC_PAGE_SIZE"),
                                free_bytes=shutil.disk_usage(root).free, uid=os.getuid(), root=str(root)))
    journal(root, "init", path=str(root), undo="archive the journal, remove only this owned session")
    print(root)
    print(json.dumps(read(root/"host.json"), ensure_ascii=False))


def check(root, env):
    host = read(root/"host.json")
    if host["root"] != str(root) or host["uid"] != os.getuid():
        raise ValueError("session directory or owner changed")
    return difference(read(root/"before.json"), inventory(env))


def actions(records):
    pending = {}
    for event in records:
        if event["action"] == "plan":
            if event["id"] in pending:
                raise ValueError("duplicate pending plan")
            pending[event["id"]] = event["change"]
        if event["action"] == "reverted":
            if event["id"] not in pending:
                raise ValueError("no such pending plan")
            del pending[event["id"]]
    return pending


def audit(root, env, kind, details):
    if not (root/"before.json").is_file():
        raise ValueError("incomplete session")
    entries = [json.loads(row) for row in (root/"journal.jsonl").read_text().splitlines()]
    pending = actions(entries)
    if kind in ("plan", "reverted"):
        if not details or not LABEL.fullmatch(details[0]):
            raise ValueError("missing or invalid change id")
        if kind == "plan":
            if len(details) != 3 or any(e.get("id") == details[0] for e in entries) or not all(details):
                raise ValueError("expected a new id, change description and undo instructions")
            journal(root, "plan", id=details[0], change=details[1], undo=details[2], before=check(root, env))
            return 0
        if len(details) != 2 or details[0] not in pending or not details[1].strip():
            raise ValueError("expected a pending id and verification evidence")
        journal(root, "reverted", id=details[0], evidence=details[1], remaining=check(root, env))
        return 0
    if kind == "run":
        if not details or not details[0] or (root/"work").resolve() != root/"work":
            raise ValueError("expected a command and a local working directory")
        journal(root, "start", argv=details, cwd="work", before=check(root, env))
        code = 125
        try:
            code = subprocess.run(details, env=env, cwd=root/"work").returncode
        finally:
            journal(root, "finish", code=code, remaining=check(root, env))
        return code if code >= 0 else 128-code
    if details:
        raise ValueError("no trailing arguments expected")
    remaining = check(root, env)
    unfinished = sum(e["action"] == "start" for e in entries) - sum(e["action"] == "finish" for e in entries)
    result = dict(changes=remaining, pending=pending, incomplete_runs=unfinished)
    journal(root, "audit", **result)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if remaining or pending or unfinished:
        print("Keep journal and backups. No automatic rollback.", file=sys.stderr)
        return 3
    print("Tracked package state and tools match. No pending plans. Keep a copy of journal.jsonl.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("init", "run", "plan", "reverted", "audit"))
    parser.add_argument("session")
    parser.add_argument("details", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error("run the journal as the test user, including when recording an administrative change")
    os.umask(0o077)
    base = Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()
    create = args.operation == "init"
    if create and args.details:
        parser.error("init needs only a session name")
    root = user_directory(base, args.session, create)
    with locked(root):
        env = isolated(root)
        if create:
            init(root, env)
            return 0
        return audit(root, env, args.operation, args.details)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
