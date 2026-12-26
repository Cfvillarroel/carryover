"""Portable adapter boundary and data integrity."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import shutil
import sqlite3
import sys
from test_core import Sandbox


class Contract(Sandbox):
    def test_offline_handoff(self):
        # PATH contains only Git. Reject attempts to use Python networking or other subprocesses.
        helper = self.home/"bin"
        helper.mkdir()
        (helper/"git").symlink_to(shutil.which("git"))
        (helper/"sitecustomize.py").write_text("""
import os, sys
def audit(event, args):
    if (event.startswith("socket.") or event == "os.system" or
            (event == "subprocess.Popen" and args[0] != "git")):
        os._exit(90)
sys.addaudithook(audit)
""")
        self.env["PATH"] = str(helper)
        self.env["PYTHONPATH"] += os.pathsep+str(helper)
        self.call(sys.executable, "-c", "import socket;socket.socket()", fail=True)
        self.env["CARRYOVER_V2_RUN"] = "reviewer"
        dest = json.loads(self.cli("identity"))["recipient"]
        self.env["CARRYOVER_V2_RUN"] = "planner"
        item = self.cli("save", "skill", "Review an offline build", "--evidence", "guide-1")
        self.assertFalse(self.cli("brief"))
        mid = self.cli("send", "--task", dest, "Check the offline build", "--key", "build-1")
        self.assertEqual(json.loads(self.cli("status", mid))["ack_count"], 0)
        self.assertEqual(self.cli("inbox"), "[]")
        self.env["CARRYOVER_V2_RUN"] = "reviewer"
        task = json.loads(self.cli("inbox"))[0]
        self.assertEqual((task["kind"], task["id"]), ("task", mid))
        self.cli("status", mid, fail=True)
        raw = self.cli("recall", "--json", "offline")
        self.assertLessEqual(len(raw), 2048)
        result = json.loads(raw)
        self.assertEqual(result["version"], 2)
        self.assertEqual(result["items"][0]["id"], item)
        self.assertEqual(result["items"][0]["evidence_preview"], "guide-1")
        init = dict(jsonrpc="2.0", id=1, method="initialize", params={"protocolVersion":"2025-06-18"})
        query = dict(jsonrpc="2.0", id=2, method="tools/call",
                     params=dict(name="carryover_recall", arguments=dict(query="offline")))
        self.assertIn("Review an offline build", self.cli("mcp", data=json.dumps(init)+"\n"+json.dumps(query)))
        self.cli("ack", mid)
        self.env["CARRYOVER_V2_RUN"] = "planner"
        self.assertEqual(json.loads(self.cli("status", mid))["ack_count"], 1)

    def test_snapshot_after_move(self):
        self.cli("save", "decision", "move test")
        backup = self.home/"backup"
        snapshot = json.loads(self.cli("export"))
        self.repo = self.b
        for invalid in (float("nan"), float("inf"), True):
            snapshot["entries"][0]["expires"] = invalid
            backup.write_text(json.dumps(snapshot))
            self.cli("restore", backup, fail=True)
        snapshot["entries"][0]["expires"] = None
        backup.write_text(json.dumps(snapshot))
        self.cli("restore", backup)
        self.cli("retire", snapshot["entries"][0]["id"])
        self.repo = self.a
        self.assertIn("move test", self.cli("brief"))

    def test_foreign_database(self):
        state = self.home/".carryover-v2"
        state.mkdir()
        db = state/"decisions.sqlite3"
        with sqlite3.connect(db) as conn:
            conn.execute("CREATE TABLE foreign_table(id integer)")
        before = db.read_bytes()
        self.cli("init", fail=True)
        self.cli("brief", fail=True)
        self.assertEqual(db.read_bytes(), before)

    def test_concurrent_writers(self):
        self.cli("save", "note", "-", data=" "+"x"*32768+"tail", fail=True)
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(lambda n: self.cli("save", "decision", "same"), range(8)))
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(len(json.loads(self.cli("export"))["entries"]), 1)
