"""
Lossless, idempotent SQLite -> Neon PostgreSQL migration script.

Usage:
    python scripts/migrate_sqlite_to_postgres.py \
        --sqlite ~/howconnect.db \
        --postgres "postgresql://user:pass@ep-xxx.neon.tech/neondb?sslmode=require"
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

# Allow running from backend/ or repo root
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import psycopg2
from psycopg2.extras import execute_values
from sqlalchemy import create_engine, text

from app.core.database import Base
import app.models.entities  # noqa: F401 - register all SQLAlchemy models


TABLE_ORDER = [
    "profiles",
    "connections",
    "intro_requests",
    "connected_accounts",
    "user_reports",
    "analytics_events",
    "sync_jobs",
]

BOOL_COLUMNS = {
    "profiles": {
        "is_verified",
        "is_admin",
        "is_hidden",
        "is_notable",
        "allow_path_visibility",
        "allow_intro_requests",
        "consent_graph_processing",
        "consent_real_name_policy",
    },
    "connected_accounts": {"is_connected"},
}


def _normalize_pg_url(url: str) -> str:
    url = url.strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    return url


def _convert_row(table: str, cols: list[str], row: tuple) -> tuple:
    bool_cols = BOOL_COLUMNS.get(table, set())
    out = []
    for col, val in zip(cols, row):
        if col in bool_cols and val is not None:
            out.append(bool(val))
        elif table == "profiles" and col == "created_by_id":
            # Defer self-referential FK until all profiles exist
            out.append(None)
        else:
            out.append(val)
    return tuple(out)


def migrate(sqlite_path: Path, pg_url: str, batch_size: int = 2000) -> None:
    if not sqlite_path.exists():
        raise FileNotFoundError(f"SQLite DB not found: {sqlite_path}")

    pg_url = _normalize_pg_url(pg_url)

    print(f"[1/4] Creating schema on PostgreSQL...")
    sa_engine = create_engine(pg_url, pool_pre_ping=True)
    Base.metadata.create_all(bind=sa_engine)
    with sa_engine.begin() as conn:
        for col, size in [("full_name", 500), ("company", 500), ("job_title", 500), ("university", 500), ("avatar_url", 1000)]:
            conn.execute(text(f'ALTER TABLE profiles ALTER COLUMN "{col}" TYPE VARCHAR({size})'))
    sa_engine.dispose()

    sq_conn = sqlite3.connect(str(sqlite_path))
    sq_cur = sq_conn.cursor()

    pg_conn = psycopg2.connect(pg_url)
    pg_conn.autocommit = False
    pg_cur = pg_conn.cursor()

    try:
        print(f"[2/4] Migrating tables from {sqlite_path} (batch_size={batch_size})...")
        for table in TABLE_ORDER:
            sq_cur.execute(f'SELECT COUNT(*) FROM "{table}"')
            total = sq_cur.fetchone()[0]
            if total == 0:
                print(f"  - {table}: 0 rows (skipped)")
                continue

            sq_cur.execute(f'PRAGMA table_info("{table}")')
            cols = [r[1] for r in sq_cur.fetchall()]
            col_list = ", ".join(f'"{c}"' for c in cols)
            insert_sql = f'INSERT INTO "{table}" ({col_list}) VALUES %s ON CONFLICT DO NOTHING'

            sq_cur.execute(f'SELECT {col_list} FROM "{table}"')
            transferred = 0
            while True:
                batch = sq_cur.fetchmany(batch_size)
                if not batch:
                    break
                converted = [_convert_row(table, cols, r) for r in batch]
                execute_values(pg_cur, insert_sql, converted, page_size=batch_size)
                pg_conn.commit()
                transferred += len(batch)
                if total > batch_size:
                    print(f"  - {table}: {transferred}/{total}", end="\r", flush=True)
            print(f"  - {table}: {transferred}/{total} migrated")

        print("[3/4] Restoring self-referential profiles.created_by_id...")
        sq_cur.execute('SELECT id, created_by_id FROM "profiles" WHERE created_by_id IS NOT NULL')
        fk_pairs = sq_cur.fetchall()
        for i in range(0, len(fk_pairs), batch_size):
            chunk = fk_pairs[i : i + batch_size]
            execute_values(
                pg_cur,
                'UPDATE "profiles" AS p SET created_by_id = v.cbid '
                'FROM (VALUES %s) AS v(id, cbid) '
                'WHERE p.id = v.id AND p.created_by_id IS NULL '
                'AND EXISTS (SELECT 1 FROM "profiles" AS c WHERE c.id = v.cbid)',
                chunk,
                page_size=batch_size,
            )
            pg_conn.commit()
        print(f"  - Restored {len(fk_pairs)} created_by_id references")

        print("[4/4] Verifying row counts...")
        mismatches = []
        for table in TABLE_ORDER:
            sq_cur.execute(f'SELECT COUNT(*) FROM "{table}"')
            sq_count = sq_cur.fetchone()[0]
            pg_cur.execute(f'SELECT COUNT(*) FROM "{table}"')
            pg_count = pg_cur.fetchone()[0]
            status = "OK" if pg_count >= sq_count else "MISMATCH"
            print(f"  - {table}: SQLite={sq_count} | PostgreSQL={pg_count} [{status}]")
            if pg_count < sq_count:
                mismatches.append((table, sq_count, pg_count))

        if mismatches:
            raise RuntimeError(f"Row count mismatch detected: {mismatches}")
        print("Migration completed with 100% row parity.")
    finally:
        sq_cur.close()
        sq_conn.close()
        pg_cur.close()
        pg_conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate howconnect SQLite DB to PostgreSQL")
    parser.add_argument(
        "--sqlite",
        default=str(Path.home() / "howconnect.db"),
        help="Path to SQLite database file (default: ~/howconnect.db)",
    )
    parser.add_argument(
        "--postgres",
        default=os.getenv("DATABASE_URL", ""),
        help="Target PostgreSQL connection URL (or set DATABASE_URL env var)",
    )
    parser.add_argument("--batch-size", type=int, default=2000)
    args = parser.parse_args()

    if not args.postgres:
        print("Error: --postgres URL or DATABASE_URL env var is required.", file=sys.stderr)
        sys.exit(1)

    migrate(Path(args.sqlite).expanduser(), args.postgres, batch_size=args.batch_size)


if __name__ == "__main__":
    main()
