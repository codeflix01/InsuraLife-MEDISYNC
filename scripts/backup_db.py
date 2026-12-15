"""Hot Online SQLite Backup, Verification, and Restore Utility for InsuraLife MEDISYNC.

Usage:
  python scripts/backup_db.py backup
  python scripts/backup_db.py restore <backup_file_path>
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def default_db_path() -> Path:
    repo = Path(__file__).resolve().parent.parent
    state_dir = Path(os.getenv("INSURALIFE_STATE_DIR", str(repo / "backend" / "runtime")))
    return state_dir / "insuralife.db"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def backup_db(db_path: Path, out_dir: Path) -> Path:
    if not db_path.exists():
        raise FileNotFoundError(f"Database file not found: {db_path}")
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_file = out_dir / f"insuralife_backup_{ts}.db"

    src = sqlite3.connect(str(db_path))
    dst = sqlite3.connect(str(backup_file))
    try:
        src.backup(dst)
        dst.commit()
    finally:
        dst.close()
        src.close()

    with sqlite3.connect(str(backup_file)) as con:
        chk = con.execute("PRAGMA integrity_check").fetchone()[0]
        if chk != "ok":
            raise RuntimeError(f"Backup integrity check failed: {chk}")

    digest = sha256_file(backup_file)
    (out_dir / f"{backup_file.name}.sha256").write_text(f"{digest}  {backup_file.name}\n", encoding="utf-8")
    print(f"BACKUP_OK file={backup_file} sha256={digest} integrity=ok")
    return backup_file


def restore_db(backup_file: Path, db_path: Path) -> None:
    if not backup_file.exists():
        raise FileNotFoundError(f"Backup file not found: {backup_file}")
    with sqlite3.connect(str(backup_file)) as con:
        chk = con.execute("PRAGMA integrity_check").fetchone()[0]
        if chk != "ok":
            raise RuntimeError(f"Refusing restore; integrity check failed: {chk}")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_target = db_path.with_suffix(".restore_tmp")
    shutil.copy2(backup_file, tmp_target)
    os.replace(tmp_target, db_path)
    print(f"RESTORE_OK target={db_path} source={backup_file} integrity=ok")


def main() -> None:
    parser = argparse.ArgumentParser(description="InsuraLife MEDISYNC DB backup & restore tool")
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup", help="Create hot online SQLite backup")
    b.add_argument("--db", type=Path, default=default_db_path())
    b.add_argument("--out", type=Path, default=default_db_path().parent / "backups")

    r = sub.add_parser("restore", help="Verify and restore SQLite backup")
    r.add_argument("backup_file", type=Path)
    r.add_argument("--db", type=Path, default=default_db_path())

    args = parser.parse_args()
    if args.cmd == "backup":
        backup_db(args.db, args.out)
    elif args.cmd == "restore":
        restore_db(args.backup_file, args.db)


if __name__ == "__main__":
    main()
