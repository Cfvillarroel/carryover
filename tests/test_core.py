"""End-to-end tests. No existing installation, credentials or personal history."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "carryover"]


class Sandbox(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.env = dict(HOME=tmp.name, PATH=os.environ["PATH"], PYTHONPATH=str(ROOT),
                        GIT_CONFIG_NOSYSTEM="1", PYTHONDONTWRITEBYTECODE="1")
        self.a, self.b = [self.home / name / "same" for name in ("a", "b")]
        self.repo = self.a
        for repo in (self.a, self.b):
            repo.mkdir(parents=True)
            self.call("git", "init", "-q", repo)
            self.call("git", "-C", repo, "remote", "add", "origin",
                      f"https://example.invalid/{repo.parent.name}/same.git")

    def call(self, *args, data="", fail=False):
        r = subprocess.run(args, cwd=self.repo, input=data, text=True,
                           env=self.env, capture_output=True)
        self.assertEqual(r.returncode != 0, fail, r.stderr)
        return r.stdout.strip()

    def cli(self, *args, **kwargs):
        return self.call(*CLI, *args, **kwargs)


class Core(Sandbox):
    def test_onboarding(self):
        legacy = self.home/".carryover"
        legacy.mkdir()
        for name in ["memory.db", "mail.db", "settings.toml", "wiki.md", "prompt", "cache"]:
            (legacy/name).write_text("legacy sentinel")
        self.env.update(CARRYOVER_CORE="1", CARRYOVER_HOME=str(legacy),
                        HEADROOM_DB=str(legacy/"memory.db"))
        self.assertIn("carryover init", self.cli())
        self.assertFalse((self.home/".carryover-v2").exists())
        self.assertIn("0 entries", self.cli("init"))
        self.assertFalse(self.cli("brief"))
        self.assertEqual(self.cli("inbox"), "[]")
        self.assertFalse(self.cli("recall", "sentinel"))
        self.cli("save", "decision", "-", data="use local storage")
        self.assertIn("1 entries", self.cli("init"))
        self.assertIn("local storage", self.cli("brief"))
        self.assertEqual(list(self.repo.iterdir()), [self.repo/".git"])
        self.assertEqual(len(list(legacy.iterdir())), 6)
        self.assertTrue(all(p.read_text()=="legacy sentinel" for p in legacy.iterdir()))
        self.assertFalse((self.home/".carryover-v2/metrics.jsonl").exists())
        self.env["CARRYOVER_V2_HOME"] = str(legacy/"nested")
        self.cli("init", fail=True)

    def test_scope_and_lifecycle(self):
        body = "Use migration mode alpha and keep all settings enabled on each new release"
        old = self.cli("save", "decision", body)
        self.assertEqual(old, self.cli("save", "decision", body))
        self.repo = self.b
        self.assertFalse(self.cli("brief"))
        self.assertNotEqual(old, self.cli("save", "decision", body))
        self.cli("save", "pending", "leak", "--replaces", old, fail=True)
        self.assertNotIn("leak", self.cli("brief"))
        self.repo = self.a
        new = self.cli("save", "decision", body.replace("alpha", "beta"),
                       "--replaces", old, "--evidence", "commit-1")
        self.assertIn("commit-1", self.cli("show", new))
        self.assertIn(new, self.cli("recall", "beta"))
        self.assertNotIn("alpha", self.cli("brief"))
        before = self.cli("export")
        self.assertIn("beta", self.cli("brief"))
        self.assertEqual(before, self.cli("export"))
        self.cli("retire", new)
        self.cli("show", new, fail=True)
        self.assertFalse(self.cli("brief"))
        self.assertEqual([m["status"] for m in json.loads(self.cli("export"))["entries"]],
                         ["superseded", "tombstone"])

    def test_limits(self):
        self.env["CARRYOVER_V2_METRICS"] = "1"
        for i in range(6):
            self.cli("save", "pending", str(i)+"λ"*600)
        self.cli("save", "note", "private note")
        out = self.cli("brief")
        self.assertLessEqual(len(out), 512)
        self.assertNotIn("private", out)
        result = self.cli("recall", "λ")
        self.assertIn("λ", result)
        self.assertLessEqual(len(result), 2048)
        self.cli("feedback", "useful")
        log = (self.home/".carryover-v2/metrics.jsonl").read_text()
        self.assertIn("useful", log)
        self.assertNotIn("λ", log)

    def test_workspace_identity(self):
        original = json.loads(self.cli("identity"))
        self.repo = self.a/"nested"
        self.repo.mkdir()
        self.assertEqual(json.loads(self.cli("identity")), original)
        self.env["CARRYOVER_V2_RUN"] = "other"
        self.assertNotEqual(json.loads(self.cli("identity"))["recipient"], original["recipient"])
        self.env.pop("CARRYOVER_V2_RUN")
        self.call("git", "-c", "user.name=test", "-c", "user.email=test@example.invalid",
                  "commit", "--allow-empty", "-qm", "fixture")
        sibling = self.home/"linked"
        self.call("git", "worktree", "add", "--detach", str(sibling))
        self.repo = sibling
        linked = json.loads(self.cli("identity"))
        self.assertEqual(linked["repo"], original["repo"])
        self.assertNotEqual(linked["recipient"], original["recipient"])

    def test_mail(self):
        self.assertEqual(self.cli("inbox"), "[]")
        self.cli("send", "bad address", "body", "--key", "k", fail=True)
        mid = self.cli("send", "@all", "do not auto execute", "--key", "k")
        self.assertEqual(mid, self.cli("send", "@all", "do not auto execute", "--key", "k"))
        for repo in (self.a, self.b):
            self.repo = repo
            self.assertEqual(json.loads(self.cli("inbox"))[0]["id"], mid)
            self.cli("ack", mid)
            self.cli("ack", mid)
            self.assertEqual(self.cli("inbox"), "[]")

    def test_snapshot(self):
        first = self.cli("save", "decision", "old")
        self.cli("save", "decision", "current", "--replaces", first)
        self.cli("retire", self.cli("save", "pending", "closed"))
        path = self.home/"snapshot.json"
        original = self.cli("export")
        path.write_text(original)
        self.cli("restore", path, fail=True)
        restored_home = self.home/"restore"
        restored_home.mkdir()
        self.env["HOME"] = str(restored_home)
        invalid = json.loads(original)
        invalid["entries"][-1]["status"] = "broken"
        path.write_text(json.dumps(invalid))
        self.cli("restore", path, fail=True)
        self.assertEqual(json.loads(self.cli("export"))["entries"], [])
        path.write_text(original)
        self.assertEqual(self.cli("restore", path), "Restored 3 entries")
        self.assertEqual(self.cli("export"), original)
        self.assertEqual(self.cli("brief"), "[decision] current")

    def test_fail_closed(self):
        self.cli("save", "pending", "secret")
        self.cli("save", "decision", "stale", "--expires", "2000-01-01T00:00:00Z", fail=True)
        db_path = self.home/".carryover-v2/decisions.sqlite3"
        with sqlite3.connect(db_path) as db:
            db.execute("BEGIN EXCLUSIVE")
            self.cli("brief", fail=True)
            self.cli("recall", "secret", fail=True)
        with sqlite3.connect(db_path) as db:
            db.execute("UPDATE entries SET expires=1")
        self.assertFalse(self.cli("brief"))
        self.repo = self.home
        self.cli("brief", fail=True)
        self.cli("recall", "secret", fail=True)


if __name__ == "__main__":
    unittest.main()
