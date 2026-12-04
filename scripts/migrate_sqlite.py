"""Copy one legacy SQLite workspace into PostgreSQL without overwriting records."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
import os

from src.platform_store import Workspace

TABLES = {
    "inspections": ("scope", "id", "created_at", "report"),
    "risk_issues": ("scope", "id", "description", "category", "severity", "likelihood", "exposure", "status", "due_date"),
    "safety_incidents": ("scope", "id", "created_at", "resolved_at", "incident"),
    "workspace_records": ("scope", "kind", "id", "created_at", "updated_at", "revision", "payload"),
}

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--scope", default="local")
    args = parser.parse_args()
    if not args.database.is_file() or not os.getenv("QORGAN_DATABASE_URL"):
        parser.error("Provide an existing SQLite backup and set QORGAN_DATABASE_URL.")
    import sqlite3
    target = Workspace(args.scope)
    with closing(sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True)) as source:
        existing = {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        with closing(target._connect()) as db, db:
            for name, columns in TABLES.items():
                if name not in existing:
                    continue
                params = ", ".join("?" for _ in columns)
                names = ", ".join(columns)
                copied = 0
                for row in source.execute(f"SELECT {names} FROM {name} WHERE scope = ?", (args.scope,)):
                    copied += db.execute(
                        f"INSERT INTO {name} ({names}) VALUES ({params}) ON CONFLICT DO NOTHING", row
                    ).rowcount
                print(f"{name}: {copied} new rows")
