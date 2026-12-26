"""Local synthetic benchmark. Optional baseline uses only tracked files at a pinned commit."""
import json
import math
import os
from pathlib import Path
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
BASE = "dce5551c0bf6032cebe902c98773282ab253ca0b"
SCRIPTS = ["carryover-recall.sh", "recall.sh", "co-inbox-hook.sh"]


def measure(mode, count=20):
    with tempfile.TemporaryDirectory() as home:
        env = dict(HOME=home, PATH=os.environ["PATH"], PYTHONPATH=str(ROOT),
                   PYTHONDONTWRITEBYTECODE="1", GIT_CONFIG_NOSYSTEM="1")
        repo = Path(home)/"demo"
        repo.mkdir()

        def run(*args, cwd=repo, payload=""):
            return subprocess.run(args, cwd=cwd, env=env, text=True, input=payload,
                                  check=True, capture_output=True).stdout.strip()

        run("git", "init", "-q")
        run("git", "remote", "add", "origin", "https://example.invalid/team/demo.git")
        rows = []
        for i in range(5020):
            scope = "demo" if i < 16 else "general" if i < 20 else "other"
            label = "target" if i < 3 else "noise"
            rows.append((str(i), f"{label} migration {i} " + "x"*180, "2026-01-01", 0.7,
                         0, json.dumps(dict(repo=scope, kind="decision" if i < 3 else "note"))))
        cli = [sys.executable, "-m", "carryover"]
        if mode == "v2":
            for name in ("demo", "general", "other"):
                folder = Path(home)/name
                if folder != repo:
                    folder.mkdir()
                    run("git", "init", "-q", cwd=folder)
                subset = [(json.loads(r[-1])["kind"], r[1]) for r in rows if json.loads(r[-1])["repo"] == name]
                run(sys.executable, "-c", """
from carryover import core
import json, sys
scope = core.identity('.')[0]
with core.connect() as db:
    for kind, text in json.load(sys.stdin):
        core.save(db, scope, kind, text)
""", cwd=folder, payload=json.dumps(subset))
            commands = [cli+["brief"], cli+["recall", "migration"], cli+["inbox"]]
        elif mode == "v1":
            data = Path(home)/".carryover"
            data.mkdir()
            for name in SCRIPTS + ["co_store.py"]:
                (data/name).write_text(run("git", "show", BASE+":claude/hooks/"+name, cwd=ROOT)+"\n")
            with sqlite3.connect(data/"memory.db") as db:
                db.execute("CREATE TABLE memories(id TEXT PRIMARY KEY,content,created_at,importance,access_count,metadata)")
                db.executemany("INSERT INTO memories VALUES(?,?,?,?,?,?)", rows)
            commands = [["bash", data/s, *(["migration"] if s=="recall.sh" else [])] for s in SCRIPTS]
        else:
            raise ValueError("choose v1 or v2")
        for title, command in zip(("brief", "recall", "inbox"), commands):
            times = []
            for n in range(count+1):
                start = time.perf_counter()
                out = run(*command, payload=json.dumps(dict(cwd=str(repo))))
                if n:
                    times.append((time.perf_counter()-start)*1000)
                if out.startswith("{"):
                    out = json.loads(out)["hookSpecificOutput"]["additionalContext"]
                hits, extra = out.count("target migration"), out.count("noise migration")
                assert hits == (0 if title=="inbox" else 3)
                assert extra == {"brief": 13 if mode=="v1" else 0, "recall":7, "inbox":0}[title]
                if mode == "v2":
                    assert len(out) <= {"brief":512, "recall":2048, "inbox":4096}[title]
            print(mode, title, len(out), hits, extra, "median/p95 ms",
                  round(statistics.median(times),1), round(sorted(times)[math.ceil(.95*count)-1],1),
                  flush=True)


if __name__ == "__main__":
    for name in sys.argv[1:] or ["v2"]:
        measure(name)
