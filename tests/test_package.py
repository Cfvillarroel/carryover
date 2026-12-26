"""Exercise the standalone program outside the source tree with a blank home."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]


class Package(unittest.TestCase):
    def test_portable_cli(self):
        with tempfile.TemporaryDirectory() as home:
            repo = Path(home)/"example"
            repo.mkdir()
            env = dict(PATH=os.environ["PATH"], HOME=home, GIT_CONFIG_NOSYSTEM="1")

            def run(*args, data=""):
                return subprocess.run(args, cwd=repo, env=env, input=data, text=True, check=True,
                                      capture_output=True).stdout.strip()

            app = run(sys.executable, ROOT/"tools/build.py")
            with zipfile.ZipFile(app) as z:
                self.assertTrue(all(p in {"__main__.py", "LICENSE"} or p.startswith("carryover/")
                                    for p in z.namelist()))
            version = run(app, "--version")
            self.assertIn(f'version = "{version}"', (ROOT/"pyproject.toml").read_text())
            self.assertFalse((Path(home)/".carryover-v2").exists())
            run("git", "init", "-q")
            self.assertIn("0 entries", run(app,"init"))
            old = run(app, "save", "decision", "Ship on Friday", "--evidence", "plan-1")
            run(app, "save", "decision", "Ship on Monday", "--replaces", old)
            self.assertEqual(run(app,"brief"), "[decision] Ship on Monday")
            self.assertFalse(run(app, "recall", "Friday"))
            self.assertIn("Monday", run(app, "recall", "ship"))
            who = json.loads(run(app, "identity"))["recipient"]
            mid = run(app, "send", who, "Check release", "--key", "review-1")
            self.assertEqual(json.loads(run(app, "inbox"))[0]["id"], mid)
            run(app, "ack", mid)
            self.assertEqual(run(app, "inbox"), "[]")
            msg = dict(jsonrpc="2.0", id=1, method="initialize", params={"protocolVersion":"2025-06-18"})
            reply = json.loads(run(app, "mcp", data=json.dumps(msg)+"\n"))
            self.assertEqual(reply["result"]["serverInfo"]["version"], version)
            self.assertFalse((Path(home)/".carryover").exists())
