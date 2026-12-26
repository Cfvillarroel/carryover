"""Versioned namespace independent of hosts and older installations."""
import os
from pathlib import Path

ROOT = Path(os.getenv("CARRYOVER_V2_HOME", Path.home()/".carryover-v2"))
DB = ROOT / "decisions.sqlite3"
if (not ROOT.is_absolute() or ROOT.is_symlink() or ROOT.resolve() == Path.home().resolve()
        or ROOT.resolve().is_relative_to((Path.home()/".carryover").resolve())
        or any(p.is_symlink() for p in (DB, ROOT/"metrics.jsonl"))):
    raise SystemExit("Choose a dedicated absolute directory for CARRYOVER_V2_HOME without linked files.")
