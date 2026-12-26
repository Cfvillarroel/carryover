import hashlib
import json
import os
import math
from pathlib import Path
import sqlite3
import subprocess
import time
import uuid
from datetime import datetime

from .state import DB, ROOT

KINDS = ("decision", "pending", "note", "skill")


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def identity(cwd):
    # A worktree shares facts with its parent, but has its own delivery address.
    path = Path(cwd).resolve(strict=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    result = subprocess.run(["git", "-C", str(path), "rev-parse", "--show-toplevel",
                             "--git-common-dir"], env=env, text=True, capture_output=True,
                            check=True, timeout=2)
    root, common = result.stdout.splitlines()

    def directory_id(folder):
        info = folder.stat()
        return f"{folder}:{info.st_dev}:{info.st_ino}:{getattr(info, 'st_birthtime', '')}"

    scope = digest(directory_id((path / common).resolve()))
    return scope, digest(scope + directory_id(Path(root).resolve()) + "\0" + os.getenv("CARRYOVER_V2_RUN", ""))


def verify(db):
    app = db.execute("PRAGMA application_id").fetchone()[0]
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if (app, version) != (0x434F5632, 2):
        raise ValueError("Expected a Carryover v2 decisions database")


def reader():
    db = sqlite3.connect(DB.as_uri()+"?mode=ro", uri=True, timeout=.2)
    try:
        verify(db)
        return db
    except Exception:
        db.close()
        raise


def connect():
    ROOT.mkdir(mode=0o700, exist_ok=True)
    os.close(os.open(DB, os.O_CREAT | os.O_WRONLY, 0o600))
    db = sqlite3.connect(DB, timeout=.3)
    db.row_factory = sqlite3.Row
    try:
        db.execute("BEGIN IMMEDIATE")
        if (db.execute("PRAGMA application_id").fetchone()[0] or
                db.execute("PRAGMA user_version").fetchone()[0] or
                db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()):
            verify(db)
            db.commit()
            return db
        db.execute("PRAGMA application_id=0x434F5632")
        db.execute("PRAGMA user_version=2")
        db.execute("""
        CREATE TABLE IF NOT EXISTS entries(
          id TEXT NOT NULL, scope TEXT NOT NULL, kind TEXT NOT NULL,
          content TEXT NOT NULL, folded TEXT NOT NULL, evidence TEXT NOT NULL,
          created REAL NOT NULL, expires REAL, status TEXT NOT NULL, successor TEXT,
          fingerprint TEXT NOT NULL, PRIMARY KEY(scope,id))""")
        db.execute("CREATE INDEX scoped ON entries(scope,status,kind,created DESC)")
        db.execute("CREATE INDEX duplicates ON entries(scope,fingerprint,status)")
        db.commit()
        return db
    except Exception:
        db.close()
        raise


def expiry(value):
    if value is None:
        return None
    date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if date.tzinfo is None:
        raise ValueError("expiry requires a timezone")
    return date.timestamp()


def save(db, scope, kind, content, evidence="", expires=None, replaces=None):
    if len(content) > 32768 or "\x00" in content:
        raise ValueError("Entry exceeds 32768 characters or contains NUL")
    content = content.strip()
    if not isinstance(evidence, str) or kind not in KINDS or not content or len(evidence) > 1024:
        raise ValueError("invalid entry or evidence")
    if expires is not None and expires <= time.time():
        raise ValueError("expiry must be in the future")
    fingerprint = digest(json.dumps([kind, content, evidence, expires]))
    match = db.execute("""SELECT id FROM entries WHERE scope=? AND fingerprint=?
                          AND status='active' LIMIT 1""", (scope, fingerprint)).fetchone()
    mid = match[0] if match else str(uuid.uuid4())
    if replaces:
        if replaces == mid:
            raise ValueError("cannot supersede itself")
        retire(db, scope, replaces, mid)
    if not match:
        db.execute("INSERT INTO entries VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (mid, scope, kind, content, content.casefold(), evidence,
                    time.time(), expires, "active", None, fingerprint))
    return mid


def retire(db, scope, mid, successor=None):
    changed = db.execute("""UPDATE entries SET status=?, successor=?
                            WHERE scope=? AND id=? AND status='active'""",
                         ("superseded" if successor else "tombstone", successor, scope, mid))
    if not changed.rowcount:
        raise ValueError("missing active entry in this repository")


def recall(scope, query=None, *, structured=False):
    if not DB.exists():
        return '{"version":2,"items":[]}' if structured else ""
    initial = query is None
    budget = 512 if initial else 2048
    where = ["scope=?", "status='active'", "(expires IS NULL OR expires>?)"]
    params = [scope, time.time()]
    if initial:
        where.append("kind IN ('decision','pending')")
    else:
        words = query.casefold().split()
        if not words or len(words) > 12 or len(query) > 512:
            raise ValueError("expected 1–12 words, at most 512 characters")
        for word in words:
            where.append("instr(folded,?)>0")
            params.append(word)
    # Only bounded snippets cross the SQLite/Python boundary.
    sql = """SELECT id,kind,substr(content,1,?),substr(evidence,1,120)
             FROM entries WHERE """ + " AND ".join(where) + """
             ORDER BY kind IN ('note','skill'), created DESC, id LIMIT ?"""
    width = 128 if initial else 144
    db = reader()
    try:
        rows = db.execute(sql, [width+1, *params, 4 if initial else 10])
        if structured:
            items = []
            for mid, kind, body, evidence in rows:
                item = dict(id=mid, kind=kind, text=body[:width], truncated=len(body)>width,
                            evidence_preview=evidence)
                candidate = json.dumps(dict(version=2, items=items+[item]), ensure_ascii=False)
                if len(candidate) > budget:
                    break
                items.append(item)
            return json.dumps(dict(version=2, items=items), ensure_ascii=False)
        out = ""
        for mid, kind, body, evidence in rows:
            prefix = f"[{kind}] " if initial else f"[{kind} {mid}] "
            line = prefix + " ".join(body[:width].split()) + ("…" if len(body)>width else "")
            if evidence and not initial:
                line += " · " + " ".join(evidence.split())[:8] + ("…" if len(evidence) > 8 else "")
            if len(out) + len(line) + 1 > budget:
                break
            out += line + "\n"
        return out.rstrip()
    finally:
        db.close()


def restore(db, scope, path):
    """Restore a single snapshot atomically into an empty scope. Preserve history."""
    if db.execute("SELECT 1 FROM entries WHERE scope=? LIMIT 1", (scope,)).fetchone():
        raise ValueError("restore requires an empty scope")
    snapshot = json.loads(Path(path).read_text())
    if snapshot["format"] != "carryover-v2":
        raise ValueError("Expected a v2 snapshot")
    rows = snapshot["entries"]
    if not isinstance(rows, list) or len({r["scope"] for r in rows}) > 1:
        raise ValueError("expected one repository")
    ids = {r["id"] for r in rows}
    for row in rows:
        mid, status, successor = row["id"], row["status"], row["successor"]
        if (str(uuid.UUID(mid)) != mid or status not in ("active", "superseded", "tombstone")
                or (status == "superseded" and (successor not in ids or successor == mid))
                or (status != "superseded" and successor is not None)):
            raise ValueError("invalid history")
        kind, content, evidence = row["kind"], row["content"], row["evidence"]
        expires = row["expires"]
        for stamp in (row["created"], *([] if expires is None else [expires])):
            if type(stamp) not in (int, float) or not math.isfinite(stamp):
                raise ValueError("invalid timestamp")
        expires = float(expires) if expires is not None else None
        if (kind not in KINDS or not isinstance(content, str) or not content.strip()
                or len(content) > 32768 or not isinstance(evidence, str) or len(evidence) > 1024):
            raise ValueError("invalid snapshot")
        fingerprint = digest(json.dumps([kind, content, evidence, expires]))
        db.execute("INSERT INTO entries VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (mid, scope, kind, content, content.casefold(), evidence, float(row["created"]),
                    expires, status, successor, fingerprint))
