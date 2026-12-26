"""Command-line adapter. No background services or automatic context injection."""
import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
from contextlib import closing

from . import __version__, core
from .state import DB, ROOT


def parse(args):
    parser = argparse.ArgumentParser(prog="carryover",
        description="Keep decisions and open work in this Git project. Start with carryover init.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="action")
    for cmd, desc in [
        ("init", "prepare empty local storage or check an existing project"),
        ("brief", "read current decisions and open work"),
        ("identity", "show project and worktree recipient IDs"),
        ("inbox", "read unacknowledged messages"),
        ("export", "write this project's history as JSON to stdout"),
        ("mcp", "serve read-only tools over stdio"),
    ]:
        sub.add_parser(cmd, help=desc)
    add = sub.add_parser("save", help="record a decision, pending task, note or skill")
    add.add_argument("kind", choices=core.KINDS)
    add.add_argument("content", help="use - to read from stdin")
    add.add_argument("--evidence", default="")
    add.add_argument("--expires", help="ISO timestamp with timezone")
    add.add_argument("--replaces", metavar="ID")
    search = sub.add_parser("recall", help="search active entries")
    search.add_argument("words", nargs="+")
    search.add_argument("--json", action="store_true", help="versioned JSON snippets")
    sub.add_parser("show", help="inspect one active entry").add_argument("id")
    sub.add_parser("retire", help="hide an entry while preserving history").add_argument("id")
    sub.add_parser("restore", help="load a v2 snapshot into an empty project").add_argument("path")
    send = sub.add_parser("send", help="send to a recipient ID or @all")
    send.add_argument("--task", action="store_true", help="label work for explicit review")
    sub.add_parser("status", help="count acknowledgements for a sent item").add_argument("id")
    send.add_argument("to")
    send.add_argument("body")
    send.add_argument("--key", required=True, help="unique retry key per sender")
    sub.add_parser("ack", help="acknowledge a message for this recipient").add_argument("id")
    sub.add_parser("feedback", help="log a local verdict").add_argument(
        "result", choices=["useful", "irrelevant", "missing"])
    opts = parser.parse_args(args)
    if not opts.action:
        parser.print_help()
    return opts


def metric(event, result, start):
    if event != "feedback" and os.getenv("CARRYOVER_V2_METRICS") != "1":
        return
    ROOT.mkdir(mode=0o700, exist_ok=True)
    data = dict(ts=int(time.time()), event=event, chars=len(result),
                ms=round((time.monotonic()-start)*1000, 2))
    if event == "feedback":
        data["result"] = result
    with (ROOT/"metrics.jsonl").open("a") as f:
        print(json.dumps(data), file=f)


def read_entry(scope, mid):
    if not DB.exists():
        raise ValueError("No entries yet")
    with closing(core.reader()) as db:
        row = db.execute("""SELECT content,evidence FROM entries
                            WHERE scope=? AND id=? AND status='active'
                            AND (expires IS NULL OR expires>?)""",
                         (scope, mid, time.time())).fetchone()
        if not row:
            raise ValueError("No active entry with that ID in this project")
        result = (row[1]+"\n"+row[0]).strip()
        return result[:2047]+"…" if len(result)>2048 else result


def records(opts, scope):
    cmd = opts.action
    if cmd == "save":
        content = sys.stdin.read(32769) if opts.content == "-" else opts.content
    with closing(core.connect()) as db, db:
        if cmd == "init":
            count = db.execute("SELECT count(*) FROM entries WHERE scope=?", (scope,)).fetchone()[0]
            return (f"Ready · {count} entries in this project.\n"
                    'Try carryover save decision "Why we chose this approach" then carryover brief.')
        if cmd == "export":
            rows = db.execute("SELECT * FROM entries WHERE scope=? ORDER BY created,id", (scope,))
            data = [{k: r[k] for k in r.keys() if k not in ("folded", "fingerprint")} for r in rows]
            return json.dumps(dict(format="carryover-v2", entries=data), ensure_ascii=False)
        db.execute("BEGIN IMMEDIATE")
        if cmd == "save":
            return core.save(db, scope, opts.kind, content, opts.evidence,
                             core.expiry(opts.expires), opts.replaces)
        if cmd == "retire":
            core.retire(db, scope, opts.id)
            return "ok"
        if cmd == "restore":
            core.restore(db, scope, opts.path)
            return f"Restored {db.total_changes} entries"
        raise ValueError("Unknown operation")


def execute(opts):
    cmd = opts.action
    if not cmd:
        return
    if cmd == "mcp":
        from . import mcp
        mcp.serve()
        return
    start = time.monotonic()
    scope, who = core.identity(Path.cwd())
    if cmd == "identity":
        print(json.dumps(dict(repo=scope, recipient=who)))
    elif cmd in ("brief", "recall", "show"):
        if cmd == "show":
            result = read_entry(scope, opts.id)
        else:
            result = core.recall(scope, None if cmd == "brief" else " ".join(opts.words),
                                 structured=getattr(opts, "json", False))
        if result:
            print(result)
        metric(cmd, result, start)
    elif cmd == "feedback":
        metric(cmd, opts.result, start)
    elif cmd in ("send", "ack", "inbox", "status"):
        from . import mail
        if cmd == "send":
            if opts.to != "@all" and not re.fullmatch("[a-f0-9]{32}", opts.to):
                raise ValueError("Use @all or a recipient from carryover identity")
            print(mail.send(opts.to, opts.body, who, opts.key, kind="task" if opts.task else "message"))
        elif cmd == "status":
            print(json.dumps(mail.status(who, opts.id)))
        elif cmd == "ack":
            if not mail.ack(who, opts.id):
                raise ValueError("Unknown message for this recipient")
            print("ok")
        else:
            print(json.dumps(mail.inbox(who), ensure_ascii=False))
    else:
        print(records(opts, scope))


def main(args=None):
    try:
        execute(parse(args))
    except subprocess.SubprocessError:
        sys.exit("Open a Git working directory and retry.")
    except (OSError, sqlite3.Error):
        sys.exit("Cannot access Git, the local store or the requested file. Check permissions and retry.")
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        if type(exc) is ValueError and str(exc).startswith(("Use ", "No ", "Unknown ", "Expected ", "Entry ")):
            sys.exit(str(exc))
        sys.exit("Invalid data. Check the command or snapshot.")
