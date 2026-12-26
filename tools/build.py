"""Build a single offline CLI using only Python's standard library."""
from pathlib import Path
import shutil
import tempfile
import zipapp

ROOT = Path(__file__).resolve().parents[1]
dest = ROOT/"dist"/"carryover"
dest.parent.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
    stage = Path(tmp)
    (stage/"carryover").mkdir()
    for file in (ROOT/"carryover").glob("*.py"):
        shutil.copy(file, stage/"carryover"/file.name)
    shutil.copy(ROOT/"LICENSE", stage)
    zipapp.create_archive(stage, dest, interpreter="/usr/bin/env python3",
                          main="carryover.cli:main", compressed=True)
print(dest)
