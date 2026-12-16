#!/usr/bin/env python3
"""Read-only Linux probe. Run from the laboratory root with Python -B -u -."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import time


X86 = ("x86", "pc")
PROC = Path("/proc")
SYS = Path("/sys")
JOBS = re.compile(r"(?:(?:clang(?:\+\+)?|gcc|g\+\+)(?:-(?:14|19))?|cc1(?:plus)?|igcc|ig\+\+|"
                  r"ninja|make|cmake|ccache|as|ld(?:\.lld(?:-19)?|\.bfd|\.mold)?|mold|llvm-bolt(?:-19)?)")
SOURCE = re.compile(r"(?:^|[\s/])([a-zA-Z_][-a-zA-Z0-9_+]{0,62}\.(?:cc|c|cpp|cxx))(?=[\s'\";]|$)")
QT_SAMPLE = re.compile(r"(?m)^([1-4]) (clean|local|spread|private|undo|warm|idle) "
                       r"(gcc|igcc|igcc-core|igcc-nocache|gcc-cache) [0-9.]+ ms \d+ obj\b")
LABELS = {
    "prepare": "Подготовка сборки", "instrument": "Сборка GCC со счётчиками",
    "train": "Сбор профиля GCC", "optimize": "Сборка GCC по профилю",
    "bolt": "Оптимизация BOLT", "package": "Сборка пакета",
    "test": "Проверка компилятора", "benchmark": "Замеры скорости",
    "done": "Этап завершён", "error": "Ошибка сборки или проверки",
}


def read(path, limit=8192):
    try:
        with path.open("rb") as f:
            return f.read(limit).decode("ascii", "replace")
    except OSError:
        return ""


def cpu_sample():
    try:
        fields = read(PROC/"stat", 512).splitlines()[0].split()
        values = [int(x) for x in fields[1:9]]
        if fields[0] == "cpu" and len(values) == 8:
            return sum(values), values[3] + values[4]
    except (IndexError, ValueError):
        pass
    return None


def cpu_percent(previous, current):
    if previous and current:
        delta = current[0] - previous[0]
        if delta > 0:
            value = 100 * (1 - (current[1]-previous[1])/delta)
            return round(max(0, min(100, value)), 1)
    return None


def memory():
    fields = {}
    for key, value in re.findall(r"(?m)^(\w+):\s*(\d+)\s+kB", read(PROC/"meminfo")):
        fields[key] = int(value)
    total = fields.get("MemTotal", 0)
    available = fields.get("MemAvailable", sum(fields.get(k, 0) for k in ("MemFree", "Buffers", "Cached")))
    used = max(total - available, 0)
    swap = max(fields.get("SwapTotal", 0) - fields.get("SwapFree", 0), 0)
    return dict(ram_total=round(total/1024), ram_used=round(used/1024), swap=round(swap/1024))


def temperature():
    values = []
    fallback = []
    for root, match, name in (("thermal", "thermal_zone*", "type"), ("hwmon", "hwmon*", "name")):
        for p in (SYS/"class"/root).glob(match):
            kind = read(p/name, 64).strip().lower()
            if kind not in {
                "x86_pkg_temp", "cpu-thermal", "cpu_thermal", "coretemp", "k10temp", "zenpower", "acpitz"
            }:
                continue
            sensors = (p/"temp",) if root == "thermal" else p.glob("temp[0-9]*_input")
            for sensor in sensors:
                raw = read(sensor, 32).strip()
                if raw.isdigit() and 0 < int(raw) <= 150000:
                    (fallback if kind == "acpitz" else values).append(int(raw)/1000)
    values = values or fallback
    return round(max(values), 1) if values else None


def lab_jobs(root, machine):
    # Inspect comm only after a UID and cwd check. No cmdline, env or process
    # tree is read. A /work bind mount must match the lab directory by inode.
    if root == root.parent or not os.access(PROC, os.R_OK | os.X_OK):
        return []
    uid, jobs = os.getuid(), []
    try:
        with os.scandir(PROC) as entries:
            for pid in entries:
                if not pid.name.isdecimal():
                    continue
                try:
                    if not pid.is_dir(follow_symlinks=False) or pid.stat(follow_symlinks=False).st_uid != uid:
                        continue
                    cwd = Path(pid.path)/"cwd"
                    where = Path(os.readlink(cwd))
                    if ".." in where.parts:
                        continue
                    if not where.is_relative_to(root):
                        if machine not in X86 or not where.is_relative_to("/work"):
                            continue
                        local = root/"box/build"/where.relative_to("/work")
                        if not inside(root, local) or not cwd.samefile(local):
                            continue
                    job = read(Path(pid.path)/"comm", 48).strip()
                    if JOBS.fullmatch(job):
                        jobs.append(job)
                except OSError:
                    continue
    except OSError:
        pass
    # Keep compiler workers visible even inside deeply recursive make.
    return sorted(jobs, key=lambda j: j in {"make", "cmake", "ninja"})[:8]


def inside(root, path):
    try:
        return path.resolve().is_relative_to(root)
    except (OSError, RuntimeError):
        return False


def tail(path, limit=12288):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode):
                return ""
            f.seek(max(0, info.st_size - limit))
            return f.read(limit).decode("ascii", "replace")
    except OSError:
        return ""


def object_count(root, path):
    if inside(root, path):
        try:
            with os.scandir(path) as entries:
                return sum(e.name.endswith(".o") and e.is_file(follow_symlinks=False) for e in entries)
        except OSError:
            pass
    return None


def qt_count(path, text, stamp):
    warm = path.name.startswith("qt-warm")
    steps = ("clean", "local", "undo", "warm", "idle") if warm else ("clean", "local", "spread", "private")
    modes = ("gcc", "igcc", "gcc-cache") if warm else ("gcc", "igcc", "igcc-core", "igcc-nocache", "gcc-cache")
    samples = {(turn, s, m) for turn, s, m in QT_SAMPLE.findall(text) if s in steps and m in modes}
    if not samples:
        # bench/edit/run.py replaces this report after each completed sample.
        # Never count a stale report when the next run has just opened its log.
        try:
            report = path.with_suffix(".json")
            if path.suffix == ".log" and report.lstat().st_mtime_ns <= stamp:
                return 0
            trials = json.loads(tail(report, 256*1024))["trials"]
            samples = {(t["round"], t["step"], s["mode"]) for t in trials for s in t["samples"]
                       if t["round"] in (1, 2, 3, 4)
                       and t["step"] in steps and s["mode"] in modes}
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            pass
    return min(60 if warm else 32, len(samples))


def progress(root, machine, jobs, now):
    desktop_or_laptop = machine in X86
    work = root/"box/build" if desktop_or_laptop else root
    native = work/"native" if desktop_or_laptop else work/"r031"
    results = work/"results" if desktop_or_laptop else work/"results/v031"
    dist = work/"project/dist" if desktop_or_laptop else work/"package031/dist"
    # Only follow the fixed, private RC tree once the builder has created
    # its architecture marker. Never mix the old object count or package
    # completion stamp into a new compiler build.
    candidate = desktop_or_laptop and inside(root, work/"native032/target") and (
        tail(work/"native032/target", 64).strip() == "x86_64-linux-gnu")
    if candidate:
        native = work/"native032"
        dist = work/"candidate/dist"
    build_log = root/("rc1-01.log" if candidate else "amd-01.log")
    if desktop_or_laptop and inside(root, work/"native040/target") and (
            tail(work/"native040/target", 64).strip() == "x86_64-linux-gnu"):
        native = work/"native040"
        dist = work/"package040/dist"
        build_log = root/"pilot-01.log"
    if not desktop_or_laptop and inside(root, work/"package040/VERSION") and (
            tail(work/"package040/VERSION",64).strip() == "0.4.0"):
        # The ARM build reuses the verified 0.3.1 kernels.
        results = work/"results/v040"
        dist = work/"package040/dist"
    # Prefer the latest complete experimental input. A partial or foreign
    # transfer must not hide the previous build.
    expected = "x86_64-linux-gnu" if desktop_or_laptop else "aarch64-linux-gnu"
    for serial, tag, name in (("041", "0.4.1~exp1", "diagnose-01.log"),
                              ("042", "0.4.1~exp2", "visibility-02.log")):
        marker = work/("native"+serial)/"target"
        version = work/("package"+serial)/"VERSION"
        if (inside(root, marker) and inside(root, version)
                and tail(marker, 64).strip() == expected
                and tail(version, 64).strip() == tag):
            native = marker.parent
            dist = version.parent/"dist"
            build_log = root/name
            if not desktop_or_laptop:
                results = work/"results"/("v"+serial)
    events = []
    safe = {}

    def add(path, phase, *, finished=False, priority=0):
        try:
            if path.parent not in safe:
                safe[path.parent] = inside(root, path.parent)
            if not safe[path.parent]:
                return False
            info = path.lstat()
            if stat.S_ISREG(info.st_mode):
                events.append((info.st_mtime_ns, priority, phase, path, finished))
                return True
        except OSError:
            pass
        return False

    optimized = False
    if inside(root, native):
        for step in ("configure", "instrument", "train", "optimize"):
            add(native/(step+".log"), "prepare" if step == "configure" else step)
        add(native/"train.ok", "train")
        # A completed compiler is only one stage. "done" would also mark
        # packaging, tests and benchmarks complete on the dashboard.
        optimized = add(native/"optimize.ok", "optimize", finished=True, priority=1)
        for name in ("cc1", "cc1plus"):
            add(native/"bolt"/(name+".instrument.log"), "bolt")
            add(native/"bolt"/(name+".optimize.log"), "bolt")
        cc1 = add(native/"bolt/final/cc1", "bolt")
        add(native/"bolt/final/cc1plus", "bolt", finished=cc1, priority=1)
    stages = []
    if desktop_or_laptop and inside(root, build_log):
        wrapper = tail(build_log)
        stages = re.findall(r"(?m)^Starting (instrument|train|optimize)\s*$", wrapper)
        if stages:
            final = re.search(r"(?m)^optimize finished in \d+ s\s*$", wrapper)
            add(build_log, stages[-1], finished=bool(optimized and final and stages[-1] == "optimize"))

    def filenames(directory):
        if not inside(root, directory):
            return set()
        try:
            with os.scandir(directory) as files:
                return {e.name for e in files if e.is_file(follow_symlinks=False)}
        except OSError:
            return set()

    arch = "amd64" if desktop_or_laptop else "arm64"
    packages = filenames(dist)
    for name in packages:
        if not (name.startswith("igcc_") and name.endswith("_"+arch+".deb")):
            continue
        if add(dist/name, "package", priority=2) and name+".sha256" in packages:
            # The shell creates the sidecar before sha256sum writes its line.
            # Observe the completion marker without hashing a large package.
            checksum = dist/(name+".sha256")
            if re.fullmatch(r"[0-9a-f]{64}  "+re.escape(name), tail(checksum, 512).strip()):
                add(checksum, "package", priority=3, finished=True)

    # A report may be rewritten after each sample or copied later. Where a
    # paired runtime log exists, only the log selects the current experiment.
    names = filenames(results)
    for name in names:
        if name.endswith(".json"):
            if name[:-5]+".log" in names:
                continue
            priority = 4
        elif name.endswith(".log"):
            priority = 5 if name == "qt-direct031.log" else 6
        else:
            continue
        if name in ("r040-bolt.log", "r041-bolt.log", "r042-bolt.log"):
            # BOLT also writes one wrapper log under results/.
            continue
        phase = "benchmark" if re.search("qt|bench|tim(e|ing)|speed|edit|cache|screen|memory", name) else "test"
        add(results/name, phase, priority=priority)
    # One Ninja edge may compile a file or do something else (moc, link, copy).
    # Report only counts and known project names, never arbitrary log content.
    project_logs = [work/"qtnight/base/results", work/"qtnight/retry/results"]
    if desktop_or_laptop:
        project_logs.append(work/"results/qt043")
    for folder in project_logs:
        for name in filenames(folder):
            if re.fullmatch(r"(?:real|ide)-(?:gcc|igcc|clang)-build[0-9]{0,2}\.log", name):
                add(folder/name, "benchmark", priority=7)
    fleet_logs = work/"results"
    for name in filenames(fleet_logs):
        if re.fullmatch(r"fleet[0-9]{2}\.log", name):
            add(fleet_logs/name, "benchmark", priority=8)
    objects = object_count(root, native/"build/gcc")
    stamp, _, phase, path, finished = max(events, default=(0, 0, "prepare", None, False))
    if path == native/"configure.log" and stages:
        phase = stages[-1]
    text = tail(path) if path and path.suffix == ".log" else ""
    qt = path is not None and bool(re.fullmatch(
        r"qt-(?:direct|confirm|release|large|relwithdeb|nocache|nopl|warm)(?:031|032|040|041|042)", path.stem))
    dg = re.fullmatch(r"dg(?:031|032|040|041|042)?-(gcc|igcc)-(core|scopes)", path.stem) if path else None
    if qt:
        limit = 60 if path.name.startswith('qt-warm') else 32
        completed = qt_count(path, text, stamp)
        phase = "done" if completed >= limit and not jobs else "benchmark"
    item = ""
    if not finished and phase in ("instrument", "optimize") and now-stamp/1e9 < 240:
        sources = [s for line in text.splitlines() if " -c " in line for s in SOURCE.findall(line)]
        if sources:
            item = sources[-1]
    failed = (r"(?im)^(?:make(?:\[\d+\])?: \*\*\*|FAILED:|FAILED \(|Traceback \(most recent|"
              r"[^ \n]+: fatal error:|(?:instrument|train|optimize) failed\b)")
    if not jobs and re.search(failed, text):
        phase, item = "error", ""
    elif not qt and phase in ("test", "benchmark") and not jobs and re.search(r"(?m)^(OK|Passed|PASS)\s*$", text):
        phase = "done"
    detail = LABELS[phase]
    if finished and not jobs:
        detail = {"optimize": "GCC собран с профилем", "bolt": "Оптимизация BOLT завершена",
                  "package": "Пакет собран"}.get(phase, detail)
    elif phase in ("instrument", "optimize") and objects is not None:
        detail += f" · {objects} .o"
    if qt and phase in ("benchmark", "done") and not (completed == limit and jobs):
        detail += f" · Qt · {completed}/{limit}"
    elif dg and phase == "test":
        language, family = dg.groups()
        count = len(set(re.findall(r"(?m)^Finished ([a-z0-9+-]+) exit [0-9]+ ", text)))
        total, part = (12, "основные") if family == "core" else (9, "C++")
        detail = f"DejaGNU · {language} · {part} · {min(count, total)}/{total}"
    elif phase == "benchmark" and path.stem == "screen-memory":
        detail += " · память"
    elif not qt and phase == "benchmark" and "qt" in path.name.lower():
        detail += " · Qt"
    if path and path.parent in project_logs:
        objects = None
        project, driver, _ = path.stem.split("-")
        label = "Qt Creator" if project == "ide" else "Qt"
        detail = f"{label} · {driver}"
        edges = re.findall(r"(?m)^\[(\d{1,7})/(\d{1,7}) [0-9.]+\] ", text)
        if edges:
            count, total = map(int, edges[-1])
            if 0 <= count <= total and total:
                detail += f" · {count}/{total} шагов"
        timing = path.with_suffix(".time")
        status = re.search(r"(?m)^\s*Exit status: (\d+)$", tail(timing, 2048)) if inside(root, timing) else None
        if status:
            phase = "done" if status[1] == "0" else "error"
            if phase == "done":
                # A phony target may leave Ninja one short of the displayed total.
                detail = f"{label} · {driver} · сборка завершена"
        elif not jobs and "ninja: build stopped:" in text:
            phase = "error"
    if path and path.parent == fleet_logs and re.fullmatch(r"fleet[0-9]{2}", path.stem):
        # Whitelist all fields displayed here. Build output may include paths or diagnostics.
        objects, item, detail = None, "", "Серия сборок"
        row = re.compile(r"(?m)^[0-9T+:-]+ (onetbb|protobuf|openssl|ffmpeg|opencv) "
                         r"(gcc|igcc|clang) (configure|build|check|failed|ok)\b")
        stages = row.findall(text)
        if stages:
            project, compiler, step = stages[-1]
            labels = {"onetbb": "oneTBB", "protobuf": "Protobuf", "openssl": "OpenSSL",
                      "ffmpeg": "FFmpeg", "opencv": "OpenCV"}
            action = {"build": "сборка", "configure": "настройка", "check": "проверка",
                      "failed": "ошибка", "ok": "проверено"}
            detail = f"{labels[project]} · {compiler} · {action[step]}"
            if step == "build":
                build = path.with_suffix("")/f"{project}-{compiler}"/"build.log"
                if inside(root, build):
                    counts = re.findall(r"(?m)^\[(\d{1,6})/(\d{1,6}) [0-9.]+\] ", tail(build))
                    if counts and 0 < int(counts[-1][0]) <= int(counts[-1][1]):
                        detail += " · " + "/".join(counts[-1])
            if step == "failed":
                phase = "error"
        end = re.search(r"(?m)^[0-9T+:-]+ completed (\d{1,2}) failures (\d{1,2})$", text)
        if end:
            total, bad = int(end[1]), int(end[2])
            if 0 <= bad <= total <= 15:
                phase = "error" if bad else "done"
                detail = f"Готово и проверено · {total-bad}/{total} сборок"
    return dict(phase=phase, objects=objects, item=item, details=detail)


def snapshot(root, machine, previous=None):
    now = time.time()
    current = cpu_sample()
    jobs = lab_jobs(root, machine)
    data = dict(ts=round(now, 3), machine=machine, cpu=cpu_percent(previous, current), **memory(),
                disk_free=round(shutil.disk_usage(root).free/2**30, 2), temp=temperature(), jobs=jobs)
    data.update(progress(root, machine, jobs, now))
    return data, current


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("machine", choices=[*X86, "arm"])
    parser.add_argument("--interval", type=float, default=6)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if not math.isfinite(args.interval) or args.interval < 1:
        parser.error("interval must be at least one second")
    root = Path.cwd()
    previous = None
    while True:
        data, previous = snapshot(root, args.machine, previous)
        print(json.dumps(data, ensure_ascii=False, allow_nan=False), flush=True)
        if args.once:
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, BrokenPipeError):
        pass
