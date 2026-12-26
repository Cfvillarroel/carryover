"""Optional, source-only bridge from a reviewed v1 JSON export. Never auto-discover."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from contextlib import closing

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from carryover import core


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--id", action="append", required=True)
    parser.add_argument("--apply", metavar="PREVIEW_DIGEST")
    args = parser.parse_args()
    target = core.identity(Path.cwd())[0]
    wanted = set(args.id)
    selected = {}
    if not args.repo or args.repo.startswith("@") or len(wanted) != len(args.id):
        raise ValueError
    for row in json.loads(args.file.read_text(encoding="utf-8")):
        mid = row.get("id")
        if mid not in wanted:
            continue
        meta = row.get("metadata") or {}
        if (mid in selected or meta.get("repo") != args.repo or
                any(r.get("kind") == "msg" or r.get("superseded_by") or
                    r.get("status", "active") != "active" for r in (row, meta))):
            raise ValueError
        expires = core.expiry(meta.get("expires_at") or row.get("expires_at"))
        content = row["content"].strip()
        if not content or len(content) > 32768 or (expires is not None and expires <= time.time()):
            raise ValueError
        selected[mid] = (content, expires)
    if set(selected) != wanted:
        raise ValueError
    payload = json.dumps([target, args.repo, selected], sort_keys=True).encode()
    digest = hashlib.sha256(payload).hexdigest()
    if args.apply is None:
        print(json.dumps(dict(target=target, notes=len(selected), digest=digest)))
        return
    if args.apply != digest:
        raise ValueError
    with closing(core.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS migrations(
                    scope TEXT, source TEXT, batch TEXT, entry TEXT, created REAL,
                    PRIMARY KEY(scope,source))""")
        for mid, (text, expires) in selected.items():
            source = hashlib.sha256(json.dumps([args.repo, mid]).encode()).hexdigest()
            evidence = "v1-" + source
            if db.execute("SELECT 1 FROM entries WHERE scope=? AND evidence=?",
                          (target, evidence)).fetchone():
                raise ValueError
            entry = core.save(db, target, "note", text, evidence, expires)
            db.execute("INSERT INTO migrations VALUES(?,?,?,?,?)",
                       (target, source, digest, entry, time.time()))
    print(json.dumps(dict(applied=len(selected), target=target, digest=digest)))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, KeyError, AttributeError, OSError, sqlite3.Error,
            subprocess.SubprocessError):
        sys.exit("Migration rejected. Check the export, project, IDs, prior imports and preview digest.")
