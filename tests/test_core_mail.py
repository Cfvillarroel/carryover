"""Synthetic mailbox tests. Every operation uses a temporary HOME."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from carryover import mail


class MailTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name) / "isolated #1"
        override = patch.object(mail, "ROOT", root)
        override.start()
        self.addCleanup(override.stop)
        home = patch.dict(os.environ, HOME=temp.name, CARRYOVER_V2_HOME=str(root))
        home.start()
        self.addCleanup(home.stop)

    def test_empty_does_not_create_anything(self):
        self.assertFalse(mail.pending("a"))
        self.assertEqual(mail.inbox("a"), [])
        self.assertFalse(mail.ack("a", "missing"))
        self.assertEqual(list(Path.home().iterdir()), [])

    def test_default_and_custom_storage_are_isolated_from_v1(self):
        legacy = Path.home() / ".carryover"
        legacy.mkdir()
        sentinel = legacy / "mail.db"
        sentinel.write_bytes(b"legacy")
        mail.send("a", "custom", "s", "k")
        self.assertTrue((mail.ROOT / "mail.db").is_file())
        env = os.environ.copy()
        del env["CARRYOVER_V2_HOME"]
        env["CARRYOVER_HOME"] = str(legacy)
        subprocess.check_call([sys.executable, "-B", "-c",
            "from carryover import mail; mail.send('a', 'default', 's', 'k')"],
            cwd=PROJECT, env=env)
        self.assertTrue((Path.home() / ".carryover-v2" / "mail.db").is_file())
        self.assertEqual(mail.inbox("a")[0]["body"], "custom")
        self.assertEqual(list(legacy.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_bytes(), b"legacy")

    def test_refuse_symlink_to_legacy_mail(self):
        legacy = Path.home() / ".carryover"
        legacy.mkdir()
        target = legacy / "mail.db"
        target.touch()
        mail.ROOT.mkdir()
        (mail.ROOT / "mail.db").symlink_to(target)
        with self.assertRaises(ValueError):
            mail.send("a", "custom", "s", "k")
        with self.assertRaises(ValueError):
            mail.inbox("a")
        with self.assertRaises(ValueError):
            mail.ack("a", "id")
        self.assertEqual(target.stat().st_size, 0)

    def test_broadcast_ack_and_restart(self):
        mid = mail.send("@all", "status", "s", "1")
        direct = mail.send("a", "private", "s", "2")
        self.assertTrue(mail.pending("b"))
        self.assertFalse(mail.ack("b", direct))
        self.assertFalse(mail.ack("a", "missing"))
        self.assertEqual([item["id"] for item in mail.inbox("a")], [mid, direct])
        self.assertTrue(mail.ack("a", mid))
        self.assertTrue(mail.ack("a", mid))
        result = subprocess.check_output([sys.executable, "-B", "-c",
            "from carryover import mail;import json;print(json.dumps([mail.inbox(i) for i in ('a','b')]))"],
            cwd=PROJECT)
        self.assertEqual(json.loads(result), [[dict(id=direct, sender="s", body="private", kind="message")],
                                              [dict(id=mid, sender="s", body="status", kind="message")]])
        self.assertTrue(mail.ack("b", mid))
        self.assertEqual(mail.status("s", mid), {"id": mid, "kind": "message", "ack_count": 2})
        self.assertEqual(mail.status("s", direct)["ack_count"], 0)
        self.assertFalse(mail.pending("b"))
        self.assertTrue(mail.pending("a"))
        self.assertTrue(mail.pending("late-workspace"))

    def test_task_receipts_are_sender_only_and_idempotent(self):
        with self.assertRaises(ValueError):
            mail.status("s", "absent")
        with self.assertRaises(ValueError):
            mail.send("a", "text", "s", "key", kind="unsupported")
        mid = mail.send("a", "text", "s", "key", kind="task")
        self.assertEqual(mid, mail.send("a", "text", "s", "key", kind="task"))
        with self.assertRaises(ValueError):
            mail.send("a", "text", "s", "key")
        self.assertEqual(mail.inbox("a")[0]["kind"], "task")
        self.assertEqual(mail.status("s", mid), {"id": mid, "kind": "task", "ack_count": 0})
        self.assertTrue(mail.ack("a", mid))
        self.assertTrue(mail.ack("a", mid))
        self.assertEqual(mail.status("s", mid), {"id": mid, "kind": "task", "ack_count": 1})
        for sender, message in [("a", mid), ("other", mid), ("s", "absent")]:
            with self.assertRaisesRegex(ValueError, "unknown sent message"):
                mail.status(sender, message)

    def test_unsupported_schemas_are_never_adopted(self):
        mail.ROOT.mkdir()
        path = mail.ROOT / "mail.db"
        for app, version in [(0, 0), (0, 2), (mail.APPLICATION_ID, 2), (mail.APPLICATION_ID, 3)]:
            db = sqlite3.connect(path)
            try:
                db.execute("CREATE TABLE IF NOT EXISTS foreign_data(value TEXT)")
                db.execute(f"PRAGMA application_id={app}")
                db.execute(f"PRAGMA user_version={version}")
                db.commit()
            finally:
                db.close()
            previous = path.read_bytes()
            for function, args in [(mail.send, ("a", "text", "s", "k")), (mail.pending, ("a",)),
                                   (mail.inbox, ("a",)), (mail.ack, ("a", "id")),
                                   (mail.status, ("s", "id"))]:
                with self.assertRaisesRegex(ValueError, "unsupported mailbox schema"):
                    function(*args)
            self.assertEqual(path.read_bytes(), previous)

    def test_concurrent_retries(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(lambda _: mail.send("a", "task", "s", "k"), range(12)))
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(len(mail.inbox("a")), 1)
        for dest, body in [("a", "changed"), ("b", "task")]:
            with self.assertRaises(ValueError):
                mail.send(dest, body, "s", "k")
        self.assertNotEqual(mail.send("a", "task", "other", "k"), ids[0])

    def test_pages_and_rejections(self):
        for body in [" ", "x" * mail.PAGE_CHARS, "\n" * 3000]:
            with self.assertRaises(ValueError):
                mail.send("a", body, "s", "k")
        with self.assertRaises(ValueError):
            mail.inbox("@all")
        with self.assertRaises(ValueError):
            mail.send("@all", "hello", "s", "")
        ids = [mail.send("a", "á" * n, "s", str(i)) for i, n in
               enumerate([4] * 20 + [2200, 2200, 200])]
        received = []
        while mail.pending("a"):
            page = mail.inbox("a")
            self.assertTrue(page)
            self.assertLessEqual(len(page), mail.PAGE_SIZE)
            self.assertLessEqual(len(json.dumps(page, ensure_ascii=False)), mail.PAGE_CHARS)
            for m in page:
                self.assertTrue(mail.ack("a", m["id"]))
                received.append(m["id"])
        self.assertEqual(received, ids)

    def test_failed_probe_does_not_ack(self):
        mid = mail.send("a", "still here", "s", "k")
        db = sqlite3.connect(mail.ROOT / "mail.db")
        try:
            db.execute("BEGIN EXCLUSIVE")
            with self.assertRaises(sqlite3.OperationalError):
                mail.pending("a")
        finally:
            db.close()
        self.assertEqual(mail.inbox("a")[0]["id"], mid)


if __name__ == "__main__":
    unittest.main()
