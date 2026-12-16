#!/usr/bin/env python3
"""Unit tests against temporary logs and an in-memory HTTP exchange. No listener."""
from http.client import HTTPResponse
from io import BytesIO
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if __package__:
    from . import server
else:
    import server


NOW = 1_800_000_000
PORT = 8273
LOCAL = f"127.0.0.1:{PORT}"


def sample(**changes):
    return dict(ts=NOW, machine="x86", phase="instrument", item="parser.cc",
                jobs=["clang++-19", "make"], cpu=55, ram_used=1200, ram_total=4096) | changes


def activity(**changes):
    return dict(ts=NOW, kind="read", machine="arm", title="Читаем журнал",
                status="ok", paths=["tools/build-gcc"]) | changes


class Exchange(server.Handler):
    """Exercise BaseHTTPRequestHandler's normal request parser, without a socket."""

    def setup(self):
        self.rfile = BytesIO(self.request)
        self.wfile = BytesIO()

    def finish(self):
        pass


class DashboardTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.board = self.root / "board"
        self.web = self.root / "static"
        self.board.mkdir()
        self.web.mkdir()
        for filename, _ in server.STATIC.values():
            (self.web / filename).write_text("fixture " + filename)
        # state() can capture DATA as a default argument. Always pass the
        # temporary board explicitly, even when the HTTP handler calls it.
        implementation = server.state
        for key, value in (("DATA", self.board), ("HERE", self.web),
                           ("state", lambda: implementation(self.board)),
                           ("time", SimpleNamespace(time=lambda: NOW))):
            replacement = patch.object(server, key, value)
            replacement.start()
            self.addCleanup(replacement.stop)

    def log(self, name, *rows):
        path = self.board / name
        path.write_text("".join(json.dumps(row) + "\n" for row in rows))
        return path

    def request(self, target="/api/state", method="GET", host=LOCAL, headers=()):
        lines = [f"{method} {target} HTTP/1.1", "Connection: close"]
        if host is not None:
            lines.append("Host: " + host)
        wire = "\r\n".join([*lines, *headers, "", ""]).encode("ascii")
        exchange = Exchange(wire, ("127.0.0.1", 42000), SimpleNamespace(server_port=PORT))
        connection = SimpleNamespace(makefile=lambda *_: BytesIO(exchange.wfile.getvalue()))
        result = HTTPResponse(connection, method=method)
        result.begin()
        self.addCleanup(result.close)
        return result

    def test_other_hosts_keep_the_scope_of_their_actual_targets(self):
        path = self.board / "summary.json"
        for host, target, count in (("x86", "Core", 358), ("arm", "all", 8648)):
            folder = self.board / host
            folder.mkdir()
            values = dict(gcc=dict(seconds=485.78, note="private"), igcc=dict(seconds=430.65))
            row = dict(target=target, jobs=4, objects=count, compilers=values)
            file = folder / "summary.json"
            for bad in (dict(jobs=10), dict(target="other"), dict(objects=count+1),
                        dict(compilers=dict(values, gcc=dict(seconds=True))), dict(compilers={})):
                file.write_text(json.dumps({**row, **bad}))
                self.assertFalse(server.large_builds(path))
            file.write_text(json.dumps(row))
            self.assertEqual(server.large_builds(path), [dict(project="real", host=host, commands=count,
                                                             clean=[[485.78, 430.65]])])
            file.unlink()

    def test_large_builds_only_known_numeric_fields(self):
        file = self.board / "report.json"
        row = dict(commands=8691, clean=[[2207.02, 1935.53]], qml=1305,
                   edits_rounds=4, caption="not public",
                   edits={s: [1510, 1290, 1] for s in ("cpp", "qml", "header", "idle")})
        file.write_text(json.dumps(dict(real=row, unknown=row)))
        data, = server.large_builds(file)
        self.assertEqual(data["project"], "real")
        self.assertEqual(data["edits"]["cpp"], [1510, 1290, 1])
        self.assertNotIn("caption", data)
        for key, bad in (("commands", 3), ("clean", [[1, 0]]), ("clean", [["x", 1]]),
                         ("clean", [[float("inf"), 10]]), ("clean", [[True, 7]]),
                         ("identical", 51), ("passed", 1)):
            file.write_text(json.dumps({"real": dict(row, **{key: bad})}))
            self.assertEqual(server.large_builds(file), [])
        row["edits"]["cpp"][0] = "secret"
        file.write_text(json.dumps(dict(real=row)))
        self.assertNotIn("edits", server.large_builds(file)[0])

    def test_clang_needs_valid_rebuild_samples_and_bounded_test_results(self):
        file = self.board / "triple.json"
        row = dict(commands=8691, clean=[[2207, 1936]], clang=2517, checks=24, clang_passed=24,
                   triples={s: [1510, 1290, 1500, 1] for s in ("cpp", "qml", "header", "idle")})
        def read():
            file.write_text(json.dumps(dict(real=row)))
            return server.large_builds(file)[0]
        self.assertEqual(read()["triples"]["cpp"][2], 1500)
        self.assertEqual(read()["clang_passed"], 24)
        row["focused"] = {key: [500, 450, 650, 1] for key in row["triples"]}
        self.assertEqual(read()["focused"]["header"][1], 450)
        row["focused"]["header"][3] = 2
        self.assertNotIn("focused", read())
        row["focused"]["header"][3] = 1
        row["clang_passed"] = 25
        self.assertNotIn("clang_passed", read())
        row["triples"]["qml"][2] = "other"
        self.assertNotIn("triples", read())
        self.assertNotIn("focused", read())
        row["clang"] = True
        self.assertNotIn("clang", read())

    def test_disconnected_board_and_stale_sample(self):
        empty = server.state()
        self.assertEqual(empty["machines"], {"x86": {}, "arm": {}, "pc": {}})
        self.assertFalse(empty["events"] or empty["reports"] or empty["inputs"])
        self.log("x86.jsonl", sample(ts=NOW-90))
        # The UI uses the actual observation time to show "Нет связи".
        first = server.state()
        self.assertGreater(first["now"] - first["machines"]["x86"]["ts"], 28)
        self.assertEqual(server.state()["machines"]["x86"]["ts"], NOW-90)
        self.assertEqual(first["machines"]["arm"], {})

    def test_partial_record_then_reconnect(self):
        file = self.log("x86.jsonl", sample(ts=NOW-90))
        chunk = json.dumps(sample(item="pt.cc")).encode()
        with file.open("ab") as writer:
            writer.write(b"not json\n\xff\n" + chunk[:-1])
            writer.flush()
            self.assertEqual(server.state()["machines"]["x86"]["ts"], NOW-90)
            writer.write(chunk[-1:] + b"\n")
        current = server.state()["machines"]["x86"]
        self.assertEqual((current["ts"], current["item"]), (NOW, "pt.cc"))

    def test_pc_is_separate_from_the_laptop_and_vm(self):
        self.log("pc.jsonl", sample(machine="pc", item="tree.cc"), sample(machine="x86"))
        self.log("pc-current.json", dict(kind="qt", machine="arm",
                 steps=dict(clean=dict(base_ms=37, igcc_ms=35, ratio=37/35))))
        self.log("focus.json", {"pc": "Замер на ПК"})
        self.log("activity.jsonl", activity(machine="pc"))
        data = server.state()
        self.assertEqual(data["machines"]["pc"]["item"], "tree.cc")
        self.assertFalse(data["machines"]["x86"] or data["machines"]["arm"])
        self.assertEqual(data["focus"]["pc"], "Замер на ПК")
        for group in ("events", "reports", "inputs"):
            self.assertEqual([entry["machine"] for entry in data[group]], ["pc"])

    def test_latest_sample_and_graph_window(self):
        self.log("x86.jsonl", sample(ts=NOW-601), sample(ts=NOW-599), sample(),
                 sample(ts=NOW+5000), sample(machine="arm"), sample(phase="unknown"))
        current = server.state()["machines"]["x86"]
        self.assertEqual(current["ts"], NOW)
        self.assertEqual([p[0] for p in current["series"]], [NOW-599, NOW])

    def test_out_of_order_copy_does_not_replace_fresh_sample(self):
        self.log("x86.jsonl", sample(), sample(ts=NOW-120, item="older.cc"))
        self.assertEqual(server.state()["machines"]["x86"]["ts"], NOW)

    def test_invalid_metrics_are_missing_not_zero(self):
        self.log("x86.jsonl", sample(cpu=float("nan"), ram_used=True, temp=500,
                                    disk_free=-1, swap=0, objects=float("inf")))
        row = server.state()["machines"]["x86"]
        self.assertEqual(row["swap"], 0)
        for field in ("cpu", "ram_used", "temp", "disk_free", "objects"):
            self.assertIsNone(row[field], field)
        json.dumps(row, allow_nan=False)

    def test_only_sampled_gcc_inputs(self):
        self.log("x86.jsonl", sample(ts=NOW-11), sample(ts=NOW-9),
                 sample(ts=NOW-8, phase="optimize", item="tree.cc"),
                 sample(ts=NOW-7, item="../outside.cc"),
                 sample(ts=NOW-6, phase="benchmark", item="project.cpp"),
                 sample(ts=NOW-5, phase="train", item="training.cpp"),
                 sample(ts=NOW-4, phase="unknown", item="unknown.cc"),
                 sample(ts=NOW-3, item="wrong.cc", machine="arm"),
                 sample(ts=NOW+500, item="future.cc"))
        self.log("arm.jsonl", sample(machine="arm", phase="optimize", item="fold-const.cc"))
        rows = server.state()["inputs"]
        self.assertEqual([r["paths"] for r in rows], [["fold-const.cc"], ["tree.cc"], ["parser.cc"]])
        self.assertTrue(all(r["kind"] == "compile" and r["origin"] == "sample" for r in rows))

    def test_telemetry_is_not_a_command_log(self):
        self.log("x86.jsonl", sample(item="clang -c private_work.cpp",
                                    jobs=["clang++-19", "cc1plus", "other-job", "make secret.target"],
                                    cmdline="hidden argv", user="hidden user"))
        row = server.state()["machines"]["x86"]
        self.assertEqual(row["item"], "")
        self.assertEqual(row["jobs"], ["clang++-19", "cc1plus"])
        self.assertNotIn("hidden", json.dumps(row))

    def test_manual_parallel_updates(self):
        self.assertEqual(server.state()["parallel"], [])
        item = dict(title="Кеш", status="test", ts=NOW, detail="Проверка объектов", private="hidden")
        self.log("parallel.json", {"tasks": [item, item | {"status": []},
                                             item | {"ts": NOW+140}, item]})
        rows = server.state()["parallel"]
        self.assertEqual(rows, [dict(title="Кеш", status="test", ts=NOW, detail="Проверка объектов")])
        self.log("parallel.json", {"tasks": [item | {"detail": "/home/testuser/src"}]*7})
        rows = server.state()["parallel"]
        self.assertEqual(len(rows), 3)
        self.assertNotIn("testuser", json.dumps(rows))
        self.log("parallel.json", {"tasks": "not a list"})
        self.assertEqual(server.state()["parallel"], [])

    def test_event_fields_origin_order_and_limits(self):
        self.log("history.jsonl", activity(ts=NOW-1, paths=["a.cc"]*100, detail="x"*3000))
        self.log("activity.jsonl", activity(origin="history", ts=NOW, title="Проверка",
                                           argv=["hidden"], environment="hidden", status="invalid"),
                 activity(kind="other"), activity(machine="other"), activity(title=" "))
        self.log("focus.json", {"title": "Делаем замер", "private": "hidden"})
        payload = server.state()
        now, old = payload["events"]
        self.assertEqual((now["origin"], now["status"], old["origin"]), ("current", "info", "history"))
        self.assertLessEqual(len(old["paths"]), 32)
        self.assertLessEqual(len(old["detail"]), 1100)
        self.assertEqual(payload["focus"]["title"], "Делаем замер")
        self.assertNotIn("hidden", json.dumps(payload))

    def test_private_addresses_and_command_arguments(self):
        self.assertEqual(server.clean("12:30:45 std::vector"), "12:30:45 std::vector")
        self.log("activity.jsonl", activity(
            title="Проверяем /Users/fixtureUser/work и /home/privateLogin/lab",
            detail="fixtureAccount@private-host.invalid 192.0.2.31 [2001:db8::32]",
            paths=["tools/build-gcc", "api_key=hidden_key"],
            command="tool --password hidden_argument", argv=["hidden_argv"]))
        payload = json.dumps(server.state(), ensure_ascii=False)
        self.assertIn("tools/build-gcc", payload)
        for value in ("fixtureUser", "privateLogin", "fixtureAccount", "private-host.invalid",
                      "192.0.2.31", "2001:db8", "hidden_key", "hidden_argument", "hidden_argv"):
            with self.subTest(value=value):
                self.assertNotIn(value, payload)

    def test_public_paths_and_digest(self):
        public = ["build/results/qt.json", "/work/native", "~/igcc-lab/home-001/work"]
        blocked = ["../outside", "/work/../outside", "/Users/account/log", "~account/log",
                   "/tmp/other", "https://example.invalid/log", "file:///tmp/log", "ssh host", {}, None]
        self.log("activity.jsonl", activity(paths=public+blocked, sha256="a"*64, id="phase-1"),
                 activity(ts=NOW-1, sha256="not a digest", id="name@machine.invalid"))
        allowed, other = server.state()["events"]
        self.assertEqual(allowed["paths"], public)
        self.assertEqual(allowed["sha256"], "a"*64)
        self.assertEqual(allowed["id"], "phase-1")
        self.assertNotIn("sha256", other)
        self.assertNotIn("id", other)

    def test_safe_build_commands_only(self):
        for command in ("tools/build-gcc instrument", "cmake --build build -j4",
                        "g++-14 -O2 -c parser.cc -o parser.o", "python3 -B tools/dashboard/probe.py pc --once"):
            with self.subTest(command=command):
                self.assertEqual(server.event(activity(command=command))["command"], command)
        for command in ("sh -c something", "gcc --password value", "cmake user@remote.invalid",
                        "python3 -c something", "cmake 192.0.2.3", "gcc ../outside",
                        "ctest [2001:db8::42]", "make remote.invalid", "make target && other",
                        "gcc /home/user/log.cc", "make\necho", "make; echo", "gcc localhost"):
            with self.subTest(command=command):
                self.assertEqual(server.event(activity(command=command))["command"], "[скрыто]")

    def test_fleet_filters_untrusted_fields(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root) / "summary.json"
            row = dict(machine="pc", project="opencv", jobs=10, secret="hidden",
                       trials={d: dict(seconds=1.5, objects=30, rss_kib=5000, extra="hidden")
                               for d in ("gcc", "igcc", "clang")})
            p.write_text(json.dumps({"rows": [row, row, {**row, "project": "hidden"}]}))
            items = server.fleet_builds(p)
            self.assertEqual(len(items), 1)
            self.assertNotIn("hidden", repr(items))
            self.assertEqual(items[0]["data"], [[1.5, 30, 5000]] * 3)
            for invalid in [None, "hidden", True, -1, float("inf")]:
                row["trials"]["gcc"]["seconds"] = invalid
                p.write_text(json.dumps({"rows": [row]}))
                self.assertEqual(server.fleet_builds(p), [])

    def test_report_only_includes_approved_metrics(self):
        def timing(**values):
            return dict(base_ms=100, igcc_ms=80, ratio=1.25, wins=2, raw="hidden") | values
        self.log("arm-current.json", dict(kind="qt", package="0.3.1", machine="x86", private="hidden",
                                         steps=dict(clean=timing(base_range_ms=[100, 140]),
                                                    spread=timing(base_ms=0), unknown=timing()),
                                         fresh=timing(), trials=["hidden"]))
        self.log("x86-current.json", dict(kind="other", steps=dict(clean=timing())))
        self.log("x86-unapproved.json", dict(kind="qt", steps=dict(clean=timing())))
        report, = server.state()["reports"]
        self.assertEqual((report["machine"], report["series"]), ("arm", "current"))
        self.assertEqual(set(report["steps"]), {"clean", "fresh"})
        self.assertTrue(report["noisy"])
        self.assertNotIn("hidden", json.dumps(report))

    def test_invalid_or_oversized_records_are_ignored(self):
        self.log("activity.jsonl", activity(title="ok"), None, [], activity(ts=True),
                 activity(title="x"*40000), activity(ts=-1))
        (self.board / "focus.json").write_bytes(b"[" * 10)
        self.log("x86-current.json", dict(kind="qt", steps={}, text="X"*1_000_001))
        data = server.state()
        self.assertEqual([r["title"] for r in data["events"]], ["ok"])
        self.assertFalse(data["reports"] or data["focus"]["title"])

    def test_bounded_log_ignores_a_truncated_first_record(self):
        # A valid JSON suffix at exactly the read boundary is still only a
        # fragment of an oversized, invalid line.
        file = self.board / "activity.jsonl"
        suffix = json.dumps(activity(title="fragment")).encode() + b"\n"
        last = json.dumps(activity(title="real")).encode() + b"\n"
        padding = b" "*(2_000_000-len(suffix)-len(last)-1) + b"\n"
        file.write_bytes(b"invalid-prefix" + suffix + padding + last)
        self.assertEqual([e["title"] for e in server.state()["events"]], ["real"])

    def test_deeply_nested_record_does_not_break_polling(self):
        deep = b"["*12000 + b"0" + b"]"*12000
        (self.board / "focus.json").write_bytes(deep)
        (self.board / "history.jsonl").write_bytes(deep + b"\n")
        self.log("activity.jsonl", activity())
        self.assertEqual(len(server.state()["events"]), 1)

    def test_invalid_unicode_does_not_break_http(self):
        self.log("activity.jsonl", activity(title="incomplete \ud800"))
        result = self.request()
        self.assertEqual(result.status, 200)
        json.loads(result.read().decode("utf-8"))

    def test_no_data_file_can_redirect_to_another_file(self):
        other = self.root / "other.json"
        other.write_text(json.dumps(activity(title="private data")) + "\n")
        for filename in ("focus.json", "activity.jsonl", "history.jsonl"):
            (self.board / filename).symlink_to(other)
        self.assertNotIn("private data", json.dumps(server.state()))

    def test_linked_board_and_non_regular_files(self):
        self.log("activity.jsonl", activity())
        self.log("focus.json", {"title": "temporary"})
        alias = self.root / "alias"
        alias.symlink_to(self.board, target_is_directory=True)
        self.assertEqual(server.records(alias / "activity.jsonl", 10), [])
        self.assertIsNone(server.datafile(alias / "focus.json"))
        (self.board / "history.jsonl").mkdir()
        self.assertEqual(len(server.state()["events"]), 1)

    def test_http_assets_are_not_symlink_redirects(self):
        other = self.root / "outside.txt"
        other.write_text("private data")
        script = self.web / "app.js"
        script.unlink()
        script.symlink_to(other)
        response = self.request("/app.js")
        self.assertNotIn(b"private data", response.read())
        self.assertIn(response.status, (403, 404))

    def test_http_only_known_routes_and_read_only(self):
        self.log("activity.jsonl", activity())
        other = self.root / "outside.txt"
        other.write_text("private data")

        def files():
            return {p: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                    for p in self.root.rglob("*")}

        before = files()
        with patch("subprocess.Popen", side_effect=AssertionError("spawned a process")), \
             patch("os.system", side_effect=AssertionError("started a shell")):
            for target in ("/outside.txt", "/../outside.txt", "/%2e%2e/outside.txt",
                           "/board/activity.jsonl", "/server.py", "/api/config"):
                with self.subTest(target=target):
                    response = self.request(target)
                    self.assertIn(response.status, (400, 403, 404))
                    self.assertNotIn(b"private data", response.read())
            for method in ("POST", "PUT", "DELETE", "PATCH"):
                with self.subTest(method=method):
                    self.assertIn(self.request(method=method).status, (403, 405, 501))
            response = self.request("/api/state?file=../outside.txt")
            self.assertNotIn(b"private data", response.read())
        self.assertEqual(files(), before)

    def test_http_get_head_and_local_hosts(self):
        for host in (LOCAL, f"localhost:{PORT}"):
            for path, mime in (("/", "text/html"), ("/api/state", "application/json"),
                               ("/app.js", "text/javascript"), ("/style.css", "text/css"),
                               ("/logo.svg", "image/svg+xml")):
                with self.subTest(host=host, path=path):
                    result = self.request(path, host=host)
                    self.assertEqual(result.status, 200)
                    self.assertEqual(result.headers.get_content_type(), mime)
                    self.assertEqual(result.headers.get("Cache-Control"), "no-store")
                    self.assertEqual(result.headers.get("X-Content-Type-Options"), "nosniff")
                    self.assertIn("frame-ancestors 'none'", result.headers["Content-Security-Policy"])
                    self.assertIsNone(result.headers.get("Access-Control-Allow-Origin"))
                    body = result.read()
                    self.assertTrue(body)
                    head = self.request(path, method="HEAD", host=host)
                    self.assertEqual(head.status, 200)
                    self.assertEqual(int(head.headers["Content-Length"]), len(body))
                    self.assertEqual(head.read(), b"")

    def test_http_refuses_ambiguous_or_external_hosts(self):
        for host in (None, "external.invalid", "127.0.0.1:1", f"localhost.invalid:{PORT}"):
            with self.subTest(host=host):
                self.assertIn(self.request(host=host).status, (400, 403))
        for headers in (("Host: other.invalid",), ("Sec-Fetch-Site: cross-site",),
                        ("Origin: https://other.invalid",),
                        ("Sec-Fetch-Site: cross-site", "Sec-Fetch-Mode: navigate")):
            with self.subTest(headers=headers):
                self.assertIn(self.request(headers=headers).status, (400, 403))
        self.assertIn(self.request("http://other.invalid/api/state").status, (400, 403, 404))
        self.assertEqual(self.request(headers=("Origin: http://"+LOCAL,)).status, 200)

    def test_poll_client_disconnecting_does_not_interrupt_next_request(self):
        wire = f"GET /api/state HTTP/1.1\r\nHost: {LOCAL}\r\n\r\n".encode("ascii")
        for after_headers in (False, True):
            class Dropped(BytesIO):
                def write(self, data):
                    if not after_headers or self.tell():
                        raise ConnectionResetError
                    return super().write(data)

            with self.subTest(after_headers=after_headers):
                class Aborted(Exchange):
                    def setup(self):
                        super().setup()
                        self.wfile = Dropped()
                Aborted(wire, ("127.0.0.1", 42000), SimpleNamespace(server_port=PORT))
            self.assertEqual(self.request().status, 200)

    def test_run_binds_loopback_only(self):
        # Stop at construction so no port can be opened, even on failure.
        with patch.object(server, "ThreadingHTTPServer", side_effect=OSError) as listener:
            with self.assertRaises(OSError):
                server.run(PORT)
        self.assertEqual(listener.call_args.args[0], ("127.0.0.1", PORT))


if __name__ == "__main__":
    unittest.main()
