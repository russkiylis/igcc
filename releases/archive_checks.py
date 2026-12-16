"""Compare published igcc files with a frozen local tree and known hashes."""
import hashlib
from io import BytesIO
from pathlib import Path, PurePosixPath
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(stream):
    sha = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        sha.update(chunk)
    return sha.hexdigest()


def inventory(tar, prefix=None):
    files = {}
    for entry in tar:
        path = PurePosixPath(entry.name)
        require(not path.is_absolute() and ".." not in path.parts, entry.name)
        if prefix:
            path = path.relative_to(prefix)
        if entry.isdir() or (not prefix and path.name == ".gitignore"):
            continue
        if prefix and path.parts[0] in ("debian-source", "corpus", "compiler.profdata",
                                        "profile-data.tar.gz", "bolt-data.tar.gz", "host", "target",
                                        "versions.txt", "reference.sha256", "profile.sha256"):
            continue
        require(entry.isfile() and path not in files, f"Unexpected entry {entry.name}")
        with tar.extractfile(entry) as content:
            files[path] = (bool(entry.mode & 0o111), digest(content))
    return files


def compare_snapshot(bundle, snapshot, version, file_count):
    ref = subprocess.check_output(["git", "archive", "--format=tar", snapshot], cwd=ROOT)
    with tarfile.open(fileobj=BytesIO(ref)) as git_tar:
        expected = inventory(git_tar)
    with tarfile.open(bundle, "r|gz") as archive:
        observed = inventory(archive, "igcc-" + version)
    changes = [str(p) for p in sorted(expected.keys() | observed.keys())
               if expected.get(p) != observed.get(p)]
    require(len(expected) == file_count and not changes, f"Source differences: {changes}")
    print(f"{len(expected)} project files match Git {snapshot[:7]} including executable bits")
