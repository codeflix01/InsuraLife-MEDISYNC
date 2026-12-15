"""Migrate persisted records from local SQLite database to a target PostgreSQL database.

Usage:
  DATABASE_URL=postgresql://user:pass@host:5432/medisync python scripts/migrate_sqlite_to_postgres.py
"""
from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from config import load_settings
from db import Database


TABLES_IN_ORDER = [
    "schema_migrations",
    "users",
    "customer_profiles",
    "user_preferences",
    "documents",
    "risks",
    "decisions",
    "policies",
    "insurance_applications",
    "offers",
    "customer_decisions",
    "claims",
    "notifications",
    "symptom_assessments",
    "health_passport_profiles",
    "medical_timeline_events",
    "passport_share_tokens",
    "family_care_profiles",
    "medical_expenses",
    "appointments",
    "asha_households",
    "asha_visits",
    "referrals",
    "healthcare_action_plans",
    "consent_records",
    "voiceback_checks",
    "careloop_events",
    "caller_phone_pins",
    "insuracall_sessions",
    "insuracall_turns",
    "audit",
]


def main() -> None:
    pg_url = os.environ.get("DATABASE_URL", "").strip()
    if not pg_url.startswith(("postgresql://", "postgres://")):
        raise SystemExit("Set DATABASE_URL=postgresql://... to run SQLite-to-PostgreSQL migration.")

    settings = load_settings()
    sqlite_path = settings.db_path
    if not sqlite_path.exists():
        raise SystemExit(f"Source SQLite database not found at {sqlite_path}")

    # Initialize target PostgreSQL schema & migrations 1..14 via Database
    pg_db = Database(settings)
    src = sqlite3.connect(str(sqlite_path))
    src.row_factory = sqlite3.Row

    with pg_db.connect() as dst:
        for tbl in TABLES_IN_ORDER:
            try:
                rows = src.execute(f"SELECT * FROM {tbl}").fetchall()
            except sqlite3.Error:
                continue
            if not rows:
                continue
            cols = list(rows[0].keys())
            placeholders = ",".join(["?"] * len(cols))
            col_sql = ",".join(cols)
            for row in rows:
                dst.execute(
                    f"INSERT OR IGNORE INTO {tbl}({col_sql}) VALUES ({placeholders})",
                    tuple(row[c] for c in cols),
                )
            print(f"Migrated {len(rows)} row(s) into {tbl}")
    src.close()
    print("MIGRATION_COMPLETE")


if __name__ == "__main__":
    main()
