"""Local Core mailbox. Reads never acknowledge or change memory relevance.

Addresses are exact, stable workspace IDs. @all reaches every workspace,
including those first seen after the send. No roster, aliases or expiry.
"""
import json
import os
import sqlite3
import uuid
from contextlib import closing

from .state import ROOT

PAGE_SIZE = 16
PAGE_CHARS = 4096
BROADCAST = "@all"
SCHEMA_VERSION = 2
APPLICATION_ID = 0x434F4D42  # COMB (Carryover mailbox)
DDL = (
    """CREATE TABLE messages (
        seq INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, dest TEXT NOT NULL,
        body TEXT NOT NULL, sender TEXT NOT NULL, send_key TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('message', 'task')),
        UNIQUE(sender, send_key))""",
    "CREATE INDEX by_dest ON messages(dest, seq)",
    """CREATE TABLE receipts (
        who TEXT NOT NULL, mid TEXT NOT NULL, PRIMARY KEY(mid, who))""",
)


def _schema(db, *, create=False):
    """Initialize only empty databases under a write lock. Never adopt foreign tables."""
    version = db.execute("PRAGMA user_version").fetchone()[0]
    app = db.execute("PRAGMA application_id").fetchone()[0]
    objects = {row[0] for row in db.execute(
        "SELECT sql FROM sqlite_master WHERE name NOT GLOB 'sqlite_*'")}
    if create and not version and not app and not objects:
        for statement in DDL:
            db.execute(statement)
        db.execute(f"PRAGMA application_id={APPLICATION_ID}")
        db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    elif app != APPLICATION_ID or version != SCHEMA_VERSION or objects != set(DDL):
        raise ValueError("unsupported mailbox schema")


def _path():
    path = ROOT / "mail.db"
    if path.is_symlink():
        raise ValueError("mail.db cannot be a symlink")
    return path


def _validate(value, field):
    if (not isinstance(value, str) or not value.strip() or len(value) > 256
            or any(not c.isprintable() for c in value)):
        raise ValueError(f"invalid {field}")
    if field in ("sender", "recipient") and value == BROADCAST:
        raise ValueError("broadcast cannot act as a workspace")


def _size(message):
    return len(json.dumps(message, ensure_ascii=False))


def send(to, body, sender, key, kind="message"):
    """Return the same ID on retry. Reusing a sender's key for new data fails."""
    _validate(to, "destination")
    _validate(sender, "sender")
    _validate(key, "key")
    if kind not in ("message", "task"):
        raise ValueError("invalid message kind")
    mid = str(uuid.uuid4())
    if not isinstance(body, str) or not body.strip() or len(body) > PAGE_CHARS:
        raise ValueError("empty or oversized message")
    if _size(dict(id=mid, sender=sender, body=body, kind=kind)) + 2 > PAGE_CHARS:
        raise ValueError("message must fit in one inbox page")

    path = _path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
    with closing(sqlite3.connect(path, timeout=1)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        _schema(db, create=True)
        prev = db.execute("SELECT id, dest, body, kind FROM messages WHERE sender=? AND send_key=?",
                          (sender, key)).fetchone()
        if prev:
            if prev[1:] != (to, body, kind):
                raise ValueError("send key already used for different data")
            return prev[0]
        db.execute("INSERT INTO messages(id, dest, body, sender, send_key, kind) VALUES(?,?,?,?,?,?)",
                   (mid, to, body, sender, key, kind))
        return mid


def _unread(who, *, probe):
    _validate(who, "recipient")
    path = _path()
    if not path.exists():
        return False if probe else []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.1)) as db:
        _schema(db)
        db.row_factory = sqlite3.Row
        unread = "NOT EXISTS (SELECT 1 FROM receipts WHERE who=? AND mid=messages.id)"
        if probe:
            return db.execute(f"SELECT 1 FROM messages WHERE dest IN (?, ?) AND {unread} LIMIT 1",
                              (who, BROADCAST, who)).fetchone() is not None
        # Merge two FIFO index scans, avoiding a sort of the entire unread backlog.
        select = f"SELECT seq, id, sender, body, kind FROM messages WHERE dest=? AND {unread}"
        rows = db.execute(f"{select} UNION ALL {select} ORDER BY seq LIMIT ?",
                          (who, who, BROADCAST, who, PAGE_SIZE))
        page = []
        used = 2  # brackets
        for row in rows:
            item = {field: row[field] for field in ("id", "sender", "body", "kind")}
            used += _size(item) + (2 if page else 0)
            if used > PAGE_CHARS:
                break
            page.append(item)
        return page


def pending(who):
    """Check for an unread message without loading message bodies."""
    return _unread(who, probe=True)


def inbox(who):
    """Oldest unread messages first. Ack to advance. Never truncate or consume."""
    return _unread(who, probe=False)


def ack(who, mid):
    """True for valid delivery including retries. A receipt belongs to one reader."""
    _validate(who, "recipient")
    _validate(mid, "message ID")
    path = _path()
    if not path.exists():
        return False
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=1)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        _schema(db)
        if not db.execute("SELECT 1 FROM messages WHERE id=? AND dest IN (?, ?)",
                          (mid, who, BROADCAST)).fetchone():
            return False
        db.execute("INSERT OR IGNORE INTO receipts(who, mid) VALUES(?, ?)", (who, mid))
        return True


def status(sender, mid):
    """Receipt count for the sender. Acknowledging a task does not complete it."""
    _validate(sender, "sender")
    _validate(mid, "message ID")
    path = _path()
    if path.exists():
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.1)) as db:
            _schema(db)
            row = db.execute("""SELECT kind, (SELECT count(*) FROM receipts WHERE mid=messages.id)
                                FROM messages WHERE id=? AND sender=?""", (mid, sender)).fetchone()
            if row:
                return {"id": mid, "kind": row[0], "ack_count": row[1]}
    raise ValueError("unknown sent message")
