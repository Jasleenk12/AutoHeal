#!/usr/bin/env python3
"""CLI and helper to persist AutoHeal incidents into SQLite."""

import argparse
import datetime
import os
import sqlite3
import sys

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "dashboard", "autoheal.db")


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS incidents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            host TEXT NOT NULL,
            service TEXT NOT NULL,
            state TEXT NOT NULL,
            action TEXT NOT NULL,
            result TEXT NOT NULL,
            verification TEXT NOT NULL,
            duration_ms INTEGER DEFAULT 0,
            details TEXT DEFAULT ''
        )
        """
    )
    conn.commit()


def record_incident(
    host: str,
    service: str,
    state: str,
    action: str,
    result: str,
    verification: str,
    duration_ms: int = 0,
    details: str = "",
    db_path: str = DEFAULT_DB_PATH,
) -> int:
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    conn = sqlite3.connect(db_path)
    try:
        ensure_schema(conn)
        cur = conn.execute(
            """
            INSERT INTO incidents (ts, host, service, state, action, result, verification, duration_ms, details)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (ts, host, service, state, action, result, verification, duration_ms, details),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Log an AutoHeal incident to SQLite")
    parser.add_argument("--host", required=True)
    parser.add_argument("--service", required=True)
    parser.add_argument("--state", required=True)
    parser.add_argument("--action", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--verification", required=True)
    parser.add_argument("--duration-ms", type=int, default=0)
    parser.add_argument("--details", default="")
    parser.add_argument("--db", default=DEFAULT_DB_PATH)
    args = parser.parse_args()

    row_id = record_incident(
        host=args.host,
        service=args.service,
        state=args.state,
        action=args.action,
        result=args.result,
        verification=args.verification,
        duration_ms=args.duration_ms,
        details=args.details,
        db_path=args.db,
    )
    print(f"Logged incident #{row_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
