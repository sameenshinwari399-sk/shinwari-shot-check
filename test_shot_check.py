"""End-to-end checks using disposable projects and the public CLI."""

import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent


class ShotCheckTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "project"
        self.root.mkdir()
        self.ledger = self.root / "shots.csv"
        self.source = self.root / "take.txt"
        self.source.write_bytes(b"first take")
        self.baseline = self.root / "lock.json"
        self.fields = (HERE / "shots.csv").read_text().strip().split(",")
        self.keep = dict(shot="one", first=0, end=24, layer="picture",
                         state="keep", approved="take.txt")
        self.new = dict(shot="two", first=24, end=48, layer="picture", state="new",
                        candidate="work/new.mp4", priority="P1", fix="Lens, light",
                        test="No flicker", failed_tests=0)
        self.write(self.keep, self.new)

    def write(self, *rows):
        with self.ledger.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, self.fields)
            writer.writeheader()
            writer.writerows(rows)

    def cli(self, mode="snapshot", *flags, error=None):
        result = subprocess.run([sys.executable, str(HERE / "shot_check.py"), mode,
                                 str(self.ledger), str(self.baseline), *flags],
                                capture_output=True, text=True, encoding="utf-8",
                                cwd=self.root.parent)
        self.assertEqual(result.returncode, int(error is not None), result.stderr)
        if error is not None:
            self.assertIn(error, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(result.stdout, "")
        return result.stdout

    def test_demo(self):
        self.ledger = HERE / "examples/shots.csv"
        self.baseline = HERE / "examples/approved_v01.json"
        plan = json.loads(self.cli("plan", "--json"))
        self.assertEqual(plan["frames"], 144)
        self.assertEqual(plan["approved_layers"], 2)
        self.assertEqual([t["action"] for t in plan["tasks"]],
                         ["DIAGNOSE FIRST", "TEST", "DEFER"])

    def test_plan_is_read_only(self):
        self.cli()
        before = {f: f.read_bytes() for f in self.root.iterdir()}
        self.assertIn("Lens, light", self.cli("plan"))
        self.assertEqual(before, {f: f.read_bytes() for f in self.root.iterdir()})

    def test_exclusive_snapshot(self):
        self.cli()
        previous = self.baseline.read_bytes()
        self.source.write_bytes(b"other")
        self.cli(error="File exists")
        self.assertEqual(previous, self.baseline.read_bytes())

    def test_changed_bytes(self):
        self.cli()
        self.source.write_bytes(b"other take")
        self.cli("plan", "--json", error="changed content")

    def test_moved_take(self):
        self.cli()
        self.source.rename(self.root / "copy.txt")
        self.write(dict(self.keep, approved="copy.txt"), self.new)
        self.cli("plan", error="changed path")

    def test_changed_cut(self):
        self.cli()
        self.write(dict(self.keep, end=20), dict(self.new, first=20))
        self.cli("plan", error="changed end")

    def test_removed_approval(self):
        self.cli()
        self.write(dict(self.new, first=0))
        self.cli("plan", error="approval removed")

    def test_added_approval(self):
        self.cli()
        self.write(self.keep, dict(self.keep, shot="two", first=24, end=48))
        self.cli("plan", error="new approval")

    def test_existing_candidate_takes_precedence(self):
        self.write(self.keep, dict(self.new, candidate="take2.txt", failed_tests=3))
        self.cli()
        (self.root / "take2.txt").write_bytes(b"candidate")
        self.assertIn("REVIEW EXISTING", self.cli("plan"))

    def test_candidate_collision_even_when_approval_comes_later(self):
        self.write(dict(self.new, candidate="take.txt"), self.keep)
        self.cli(error="conflicts with approved")

    def test_hard_link_collision(self):
        (self.root / "alias.txt").hardlink_to(self.source)
        self.write(self.keep, dict(self.new, candidate="alias.txt"))
        self.cli(error="conflicts with approved")

    def test_external_link(self):
        try:
            (self.root / "link").symlink_to(self.root.parent, target_is_directory=True)
        except OSError:
            self.skipTest("directory symlinks unavailable")
        self.write(self.keep, dict(self.new, candidate="link/out.txt"))
        self.cli(error="outside project")

    def test_invalid_paths(self):
        for dest, reason in [("../out", "project-relative"), (str(self.source), "project-relative"),
                             ("lock.json", "baseline"), ("shots.csv", "ledger"),
                             ("take.txt/nested", "directory")]:
            with self.subTest(dest=dest):
                self.write(self.keep, dict(self.new, candidate=dest))
                self.cli(error=reason)
                self.assertFalse(self.baseline.exists())

    def test_duplicate_output(self):
        self.write(self.keep, self.new, dict(self.new, layer="sound"))
        self.cli(error="duplicates")

    def test_conflicting_directories(self):
        for paths in [("out", "out/f"), ("out/f", "out")]:
            self.write(self.keep, dict(self.new, candidate=paths[0]),
                       dict(self.new, layer="sound", candidate=paths[1]))
            self.cli(error="directory")

    def test_timeline(self):
        for start in (23, 25):
            self.write(self.keep, dict(self.new, first=start))
            self.cli(error="gap or overlap")
        self.write(self.keep, self.new, dict(self.new, layer="fx", first=25))
        self.cli(error="identical frames")
        self.write(self.keep, dict(self.new, layer="fx"))
        self.cli(error="missing picture")

    def test_invalid_task(self):
        for field, value in [("priority", "P4"), ("fix", ""), ("test", ""),
                             ("failed_tests", -1), ("layer", "a/b"), ("first", "abc"),
                             ("approved", "take.txt"), ("state", "unknown")]:
            with self.subTest(field=field):
                self.write(self.keep, dict(self.new, **{field: value}))
                self.cli(error="line 3")

    def test_bad_ledger(self):
        self.ledger.write_text("shot,first\n")
        self.cli(error="missing columns")
        self.write(self.keep, self.keep)
        self.cli(error="repeated")
        self.write()
        self.cli(error="no shot rows")

    def test_zero_length_media(self):
        self.source.write_bytes(b"")
        self.cli(error="nonempty")

    def test_bad_baseline(self):
        self.baseline.write_text("[]")
        self.cli("plan", error="JSON object")

    def test_patch_with_unicode(self):
        self.cli()
        patch = dict(self.keep, state="patch", candidate="work/رڼا.mp4",
                     priority="P0", fix="رڼا", test="Keep light stable")
        self.write(self.new, patch)
        tasks = json.loads(self.cli("plan", "--json"))["tasks"]
        self.assertEqual(tasks[0]["fix"], "رڼا")
        self.assertEqual(tasks[0]["priority"], "P0")


if __name__ == "__main__":
    unittest.main()
