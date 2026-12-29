#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import gzip
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import session_report as report

DATA = Path(__file__).resolve().parents[1]/"editor/results"


def load(key):
    return json.loads(gzip.decompress((DATA/(key+".json.gz")).read_bytes()))


def example():
    return next(v for v in load("lean")["runs"] if v["side"] == "live")["report"]


def cli(data, *flags):
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/"personal-name.json"
        path.write_text(data if isinstance(data, str) else json.dumps(data))
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            ret = report.main([str(path), *flags])
    return ret, out.getvalue(), err.getvalue()


class SessionReport(unittest.TestCase):
    def test_total(self):
        data = example()
        raw = data["steps"]
        value, rows = report.summarize(data)
        self.assertEqual(len(rows), 13)
        self.assertEqual(value["ns"], sum(r["ns"] for r in raw) + data["close_ns"])
        self.assertEqual(value["subsequent_builds"], 12)
        self.assertEqual(value["modes"], {"single": 8, "nested": 21})
        self.assertEqual(value["reasons"], {"initial build": 6, "unmatched": 2})
        self.assertEqual((value["launched"], value["served"], value["reused"], value["direct"]),
                         (37, 29, 26, 8))

    def test_active(self):
        data = example()
        del data["close_ns"]
        data["steps"] = data["steps"][:1]
        ret, out, err = cli(data, "--lang", "ru", "--details")
        self.assertEqual((ret, err), (0, ""))
        self.assertIn("открыта", out)
        self.assertIn("первый шаг", out)
        self.assertNotIn("медиана", out)
        t, _ = report.summarize(data)
        self.assertIsNone(t["close_ns"])
        self.assertIsNone(t["subsequent_median_ns"])

    def test_failure_then_repair_and_noop(self):
        sample = load("smoke")["sessions"][2]
        steps = [d["step"] for d in sample["steps"]]
        data = dict(format=1, mode="edit", version="0.5.1~lab3", interactive=True,
                    jobs=sample["jobs"], check=sample["check"], steps=steps)
        a, _ = report.summarize(data)
        self.assertEqual((a["failed"], a["last_status"]), (1, 0))
        self.assertEqual(a["reasons"]["diagnostic"], 1)
        self.assertEqual(a["reasons"]["changed search"], 1)
        self.assertEqual(a["subsequent_builds"], sum(1 for s in steps[1:] if s["launched"] and not s["status"]))
        self.assertEqual(cli(data)[0], 0)
        data["steps"] = steps[:8]
        self.assertEqual(cli(data)[0], 1)
        data["steps"] = [next(s for s in steps if not s["launched"])]
        self.assertIn("No launcher calls", cli(data)[1])

    def test_mismatch(self):
        data = load("lean-check")["runs"][0]["report"]
        s = data["steps"][-1]
        s.update(status=1, direct=1, served=0, verified=0, reused=0, results={"mismatch": 1})
        s["events"][0].update(result="mismatch", different=["obj","deps"])
        code, out, err = cli(data, "--json")
        self.assertEqual((code, err), (1, ""))
        self.assertEqual(json.loads(out)["different"], {"obj": 1, "deps": 1})
        self.assertIn("Mismatch", cli(data)[1])
        self.assertIn("контрольную", cli(data, "--lang", "ru")[1])
        s["status"] = 0
        self.assertEqual(cli(data)[0], 2)

    def test_no_private_fields(self):
        data = example()
        s = data["steps"][0]
        event = next(e for e in s["events"] if e["result"] == "initial build")
        event.update(result="secret-reason", path="secret-name", id="secret-id", extra="secret-code")
        s["results"]["initial build"] -= 1
        s["results"]["secret-reason"] = 1
        for flags in ([], ["--json"], ["--details", "--lang", "ru"]):
            code, out, err = cli(data, *flags)
            self.assertEqual(code, 0)
            self.assertNotIn("secret", out + err)
            self.assertIn("other", out)
            for field in ("sha256", "maxrss", "personal-name", s["events"][-1]["id"]):
                self.assertNotIn(field, out + err)

    def test_invalid(self):
        for bad in ("{", "{}", "[]", '{"format":1, "format":2}', '{"private":'):
            code, out, err = cli(bad)
            self.assertEqual((code, out), (2, ""))
            self.assertNotIn("private", err)
            self.assertNotIn("personal-name", err)
        for field, value in (("launched", 0), ("verified", 1), ("reused", 16),
                             ("served", 23), ("direct", 0), ("ns", True), ("status", "0")):
            data = example()
            data["steps"][0][field] = value
            self.assertEqual(cli(data)[0], 2, field)
        with self.assertRaises(ValueError):
            json.loads('{"x":1,"x":1}', object_pairs_hook=report.unique)

    def test_stream(self):
        src = DATA.parents[1]/"debug/results/sdktool-debug-checked.json.gz"
        data = json.loads(gzip.decompress(src.read_bytes()))["runs"][0]["report"]
        result, rows = report.summarize(data)
        self.assertTrue(result["overlap"])
        stats = result["stream"]
        self.assertEqual((stats["attempts"], stats["accepted"]), (12, 12))
        self.assertEqual(stats["bytes"], sum(r["stream"]["bytes"] for r in rows))
        self.assertGreater(stats["early_bytes"], 0)
        self.assertIn("--overlap", cli(data)[1])
        self.assertIn("ассемблеру", cli(data, "--lang", "ru")[1])
        for k, value in (("overlap", False), ("jobs", 1), ("version", "0.5.1~lab3")):
            self.assertEqual(cli(dict(data, **{k: value}))[0], 2)
        event = data["steps"][1]["events"][0]
        event["early_bytes"] = event["bytes"]+1
        self.assertEqual(cli(data)[0], 2)

    def test_explain_forwarding(self):
        src = DATA.parents[1]/"headers/results/changes.json.gz"
        data = json.load(gzip.open(src))["cases"]["_p.h"]["runs"][2]["report"]
        for language,fragment in (("ru","Изменился поиск заголовка"),("en","Header lookup changed")):
            code,out,err = cli(data,"--lang",language,"--details")
            self.assertEqual((code,err),(0,""))
            self.assertIn("changed search",out)
            self.assertIn(fragment,out)
            self.assertNotIn(fragment,cli(data,"--lang",language)[1])
            self.assertNotIn(fragment,cli(data,"--lang",language,"--json")[1])
            for row in data["steps"]:
                for event in row["events"]:
                    self.assertNotIn(event["id"],out)

    def test_guards(self):
        src = DATA.parents[1]/"headers/results/mixed-screen.json.gz"
        runs = json.load(gzip.open(src))["cases"][0]["runs"]
        data = next(v["report"] for v in runs if v["side"] == "trial")
        summary,rows = report.summarize(data)
        self.assertTrue(summary["guards"] and summary["keep"])
        self.assertEqual(rows[0]["special"], {"retained": 1, "retained_reuse": 0, "guarded": 6})
        self.assertIn("Принято через #ifndef", cli(data,"--lang","ru")[1])
        self.assertIn("Selected file",cli(data)[1])
        self.assertEqual(cli(dict(data,keep=False))[0],2)
        self.assertEqual(cli(dict(data,guards=False))[0],2)
        self.assertEqual(cli(dict(data,guards=1))[0],2)
        self.assertEqual(cli(dict(data,version="0.5.1~lab4"))[0],2)
        event=next(e for e in data["steps"][0]["events"] if e.get("guarded"))
        event["mode"]="single"
        self.assertEqual(cli(data)[0],2)

    def test_archived_sessions(self):
        def find(data):
            if isinstance(data, dict):
                if all(k in data for k in ("format", "version", "steps", "check")):
                    yield data
                else:
                    for v in data.values():
                        yield from find(v)
            elif isinstance(data, list):
                for v in data:
                    yield from find(v)
        versions, modes = set(), set()
        paths = list(DATA.glob("*.json.gz")) + list((DATA.parents[1]/"debug/results").glob("*.json.gz"))
        paths.extend((DATA.parents[1]/"headers/results").glob("*.json.gz"))
        for path in paths:
            for data in find(json.loads(gzip.decompress(path.read_bytes()))):
                copy = deepcopy(data)
                t, _ = report.summarize(copy)
                self.assertEqual(copy, data)
                self.assertTrue(t["closed"])
                self.assertEqual(t["served"]+t["direct"], t["launched"])
                versions.add(t["version"])
                modes.add(t["mode"])
        self.assertEqual(versions, set(report.VERSIONS))
        self.assertEqual(modes, {"build", "edit"})


if __name__ == "__main__":
    unittest.main()
