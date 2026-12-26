import json
from pathlib import Path
import sys
from test_core import Sandbox

ROOT = Path(__file__).resolve().parents[1]


class Migration(Sandbox):
    def test_preview_apply_and_rollback(self):
        source = self.home/"export.json"
        source.write_text(json.dumps([
            dict(id="one", content="chosen", metadata=dict(repo="demo")),
            dict(id="two", content="unselected", metadata=dict(repo="demo")),
            dict(id="three", content="other", metadata=dict(repo="elsewhere")),
            dict(id="four", content="broadcast", metadata=dict(repo="demo", kind="msg")),
            dict(id="five", content="retired", metadata=dict(repo="demo", superseded_by="one"))
        ]))
        original = source.read_bytes()
        args = [sys.executable, ROOT/"tools/migrate.py", source, "--repo", "demo", "--id", "one"]
        for other in ("three", "four", "five"):
            self.call(*args, "--id", other, fail=True)
        preview = json.loads(self.call(*args))
        self.assertFalse((self.home/".carryover-v2").exists())
        self.repo = self.b
        self.call(*args, "--apply", preview["digest"], fail=True)
        self.repo = self.a
        self.call(*args, "--apply", preview["digest"])
        self.assertFalse(self.cli("brief"))
        self.assertIn("chosen", self.cli("recall", "chosen"))
        rows = json.loads(self.cli("export"))["entries"]
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["evidence"].startswith("v1-"))
        self.cli("retire", rows[0]["id"])
        self.call(*args, "--apply", preview["digest"], fail=True)
        self.assertFalse(self.cli("recall", "chosen"))
        self.assertEqual(source.read_bytes(), original)
