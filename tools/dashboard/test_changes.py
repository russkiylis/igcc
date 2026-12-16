"""Check the public catalogue, patch coverage and offline rendering."""
import base64
import hashlib
import json
from pathlib import Path
import re
import tempfile
import unittest

if __package__:
    from . import change_data, server, snapshot
else:
    import change_data, server, snapshot

ROOT = server.HERE.parents[1]


class ChangeTest(unittest.TestCase):
    def setUp(self):
        self.data = change_data.read_public(server.HERE, server.contents)
        self.rows = self.data["rows"]

    def test_linked_evidence(self):
        for name in change_data.SETS:
            self.assertTrue((server.HERE / "catalog" / (name + ".json")).is_file(), name)
        self.assertGreaterEqual(len(self.rows), 40)
        for row in self.rows:
            for path in row["refs"]:
                with self.subTest(card=row["id"], path=path):
                    self.assertTrue((ROOT / path).is_file())
                    self.assertTrue((ROOT / path).resolve().is_relative_to(ROOT))

    def test_all_release_patches_have_a_unique_shipped_note_and_match_bytes(self):
        diffs = {str(p.relative_to(ROOT)): p.read_text() for p in (ROOT / "patches").glob("*.patch")}
        shown = self.data["patches"]
        self.assertEqual(diffs, {p: d for p, d in shown.items() if p.startswith("patches/")})
        linked = {ref for row in self.rows for ref in row["refs"] if ref.endswith(".patch") or ref == "review/simd/shuffle.h"}
        self.assertEqual(linked, set(shown))
        for path in linked:
            self.assertEqual(shown[path], (ROOT / path).read_text())
        for patch in diffs:
            self.assertEqual([x["state"] for x in self.rows if patch in x["refs"]], ["shipped"])

    def test_no_private_fields_or_ambiguous_references(self):
        first = self.rows[0]
        self.assertRaises(ValueError, change_data.validate, [first, first])
        for bad in (dict(state="best"), dict(area="auto"), dict(what=""),
                    dict(cmd="junk"), dict(title="path /home/example/"),
                    dict(id="bad/1"), dict(refs=["build/board/activity.jsonl"]),
                    dict(refs=["file/../../tmp/log"]), dict(refs=["/etc/profile"]), dict(refs=[])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                change_data.validate([dict(first, **bad)])

    def test_public_reader_never_opens_a_catalogue_reference(self):
        seen = []
        def read(path, limit):
            seen.append(path.relative_to(ROOT).as_posix())
            return server.contents(path, limit)
        change_data.read_public(server.HERE, read)
        self.assertCountEqual(seen, [f"tools/dashboard/catalog/{stem}.json" for stem in change_data.SETS]
                              + [f"patches/{p}.patch" for p in change_data.PATCHES]
                              + [f"review/{p}.patch" for p in change_data.EXPERIMENTS] + ["review/simd/shuffle.h"])

    def test_snapshot_has_no_external_resources_or_live_data_execution(self):
        raw = "</script><script>alert('not code')</script><&"
        state = {"focus": {"title": raw}, "events": []}
        result = snapshot.html(state, self.data)
        self.assertNotIn(raw, result)
        self.assertIn("connect-src 'none'", result)
        self.assertEqual(result.count("<script"), 2)
        self.assertNotRegex(result, r'(?:src|href)="(?:/|https?://)')
        body = re.search(r'<script id="archive" type="application/json">(.*?)</script>', result)[1]
        self.assertEqual(json.loads(body), dict(state=state, changes=self.data))
        script = re.search(r"<script>(.*?)</script>", result, flags=re.S)[1]
        hash64 = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn(f"script-src 'sha256-{hash64}'", result)

    def test_all_agent_and_stand_views_are_available(self):
        page = (server.HERE / "index.html").read_text()
        for machine in server.MACHINES:
            self.assertIn(f'<option value="{machine}">', page)
        for view in ("overview", "changes", "activity", "files", "read", "results"):
            self.assertIn(f'href="#{view}"', page)
        self.assertNotIn(chr(96) + "media", (server.HERE / "style.css").read_text())

    def test_pc_jobs_have_their_own_lifecycle(self):
        if __package__:
            from . import probe
        else:
            import probe
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            # A laptop path convention on a PC. An ARM log here would be unrelated.
            p = root / "box/build/native/instrument.log"
            p.parent.mkdir(parents=True)
            p.write_text("clang++-19 -c gcc/optabs.cc\n")
            values = probe.progress(root, "pc", ["clang++-19"], p.stat().st_mtime + 2)
            self.assertEqual((values["phase"], values["item"]), ("instrument", "optabs.cc"))
            self.assertEqual(probe.progress(root, "arm", [], p.stat().st_mtime)["phase"], "prepare")


if __name__ == "__main__":
    unittest.main()
