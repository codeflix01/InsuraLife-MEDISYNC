"""Production PostgreSQL Adapter with Connection Pooling, SQL Translation & Migrations.

Activated automatically by `Database` when `DATABASE_URL` starts with `postgresql://` or `postgres://`.
Requires `psycopg[binary]>=3.2` and `psycopg-pool>=3.2` (`pip install -r backend/requirements-postgres.txt`).
Never silently falls back to SQLite when a PostgreSQL URL is explicitly configured — fails closed
with clear diagnostic errors if driver or server connectivity is missing.
"""
from __future__ import annotations

from contextlib import contextmanager
import re
from typing import Any


def translate_sqlite_sql_to_postgres(sql: str, *, escape_percent_literals: bool = False) -> str:
    """Translate parameterized SQLite DDL/DML syntax to valid PostgreSQL syntax safely."""
    out = sql.strip()
    if not out:
        return out
    out = re.sub(r"\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b", "BIGSERIAL PRIMARY KEY", out, flags=re.I)
    out = re.sub(r"\bid\s+INTEGER\s+PRIMARY\s+KEY\b", "id BIGSERIAL PRIMARY KEY", out, flags=re.I)
    out = re.sub(r"\bBLOB\b", "BYTEA", out, flags=re.I)

    # Convert INSERT OR IGNORE INTO tbl(...) VALUES (...) -> INSERT INTO tbl(...) VALUES (...) ON CONFLICT DO NOTHING
    if re.search(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\b", out, flags=re.I):
        out = re.sub(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\b", "INSERT INTO", out, flags=re.I)
        if "ON CONFLICT" not in out.upper():
            out = out.rstrip(";") + " ON CONFLICT DO NOTHING"

    # Replace `?` placeholders outside single-quoted string literals with `%s`,
    # and escape literal `%` inside single-quoted string literals (e.g. LIKE '%FOO%') for psycopg3.
    parts = re.split(r"('(?:''|[^'])*')", out)
    for i in range(len(parts)):
        if i % 2 == 0:
            parts[i] = parts[i].replace("?", "%s")
        elif escape_percent_literals:
            parts[i] = parts[i].replace("%", "%%")
    return "".join(parts)


class _HybridRow(dict):
    """Row object supporting both dict['col'] and sqlite3.Row-style row[0] positional lookup."""

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)

    def keys(self):
        return list(super().keys())


class _PostgresCursorCompat:
    """Thin wrapper giving sqlite3-like lastrowid / fetchone / fetchall behavior on psycopg."""

    def __init__(self, cur):
        self._cur = cur
        self.lastrowid = None

    @property
    def rowcount(self) -> int:
        return self._cur.rowcount

    def fetchone(self):
        row = self._cur.fetchone()
        return _HybridRow(row) if isinstance(row, dict) else row

    def fetchall(self):
        return [_HybridRow(r) if isinstance(r, dict) else r for r in self._cur.fetchall()]


class _PostgresConnCompat:
    """Sqlite-compatible connection facade backed by psycopg connection + dict_row."""

    def __init__(self, raw_con):
        self._con = raw_con

    def execute(self, sql: str, params: tuple | list = ()) -> _PostgresCursorCompat:
        s_strip = sql.strip()
        # Emulate PRAGMA table_info(tbl) -> information_schema.columns
        m = re.match(r"^PRAGMA\s+table_info\(([^)]+)\)$", s_strip, flags=re.I)
        if m:
            tbl = m.group(1).strip().strip("'\"")
            cur = self._con.execute(
                "SELECT column_name AS name FROM information_schema.columns WHERE table_schema='public' AND table_name=%s",
                (tbl.lower(),),
            )
            return _PostgresCursorCompat(cur)
        if re.match(r"^PRAGMA\b", s_strip, flags=re.I):
            return _PostgresCursorCompat(self._con.execute("SELECT 1"))

        has_params = bool(params)
        pg_sql = translate_sqlite_sql_to_postgres(s_strip, escape_percent_literals=has_params)
        is_insert_users = bool(re.match(r"^INSERT\s+INTO\s+users\b", pg_sql, flags=re.I)) and "RETURNING" not in pg_sql.upper()
        if is_insert_users:
            pg_sql = pg_sql.rstrip(";") + " RETURNING id"
        cur = self._con.execute(pg_sql, params) if has_params else self._con.execute(pg_sql)
        wrapped = _PostgresCursorCompat(cur)
        if is_insert_users:
            row = cur.fetchone()
            if row and "id" in row:
                wrapped.lastrowid = row["id"]
        return wrapped

    def executescript(self, script: str) -> None:
        for stmt in script.split(";"):
            clean = stmt.strip()
            if not clean:
                continue
            self.execute(clean)


class PostgresPoolManager:
    """Manages psycopg connection pool when DATABASE_URL is configured."""

    def __init__(self, dsn: str, min_size: int = 2, max_size: int = 10):
        try:
            import psycopg  # noqa: F401
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL DATABASE_URL configured, but psycopg/psycopg_pool is not installed. "
                "Install with: pip install -r backend/requirements-postgres.txt"
            ) from exc

        self.dsn = dsn
        self._pool = ConnectionPool(
            conninfo=dsn,
            min_size=min_size,
            max_size=max_size,
            kwargs={"row_factory": dict_row, "autocommit": False},
            open=True,
        )

    @contextmanager
    def connect(self):
        with self._pool.connection() as raw_con:
            compat = _PostgresConnCompat(raw_con)
            try:
                yield compat
                raw_con.commit()
            except Exception:
                raw_con.rollback()
                raise

    def close(self):
        self._pool.close()
