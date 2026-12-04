"""Additive workspace records shared by the management app and optional services."""
import json
import os
from contextlib import closing
from datetime import datetime, timezone
from uuid import uuid4

from src.database import InspectionStore


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class PostgresConnection:
    def __init__(self, url):
        import psycopg
        self.connection = psycopg.connect(url, connect_timeout=8)

    def execute(self, sql, args=()):
        return self.connection.execute(sql.replace("?", "%s"), args)

    def __enter__(self):
        self.connection.__enter__()
        return self

    def __exit__(self, *exc):
        return self.connection.__exit__(*exc)

    def close(self):
        self.connection.close()


class Workspace(InspectionStore):
    def __init__(self, scope, path=None):
        self.url = os.environ.get("QORGAN_DATABASE_URL") if path is None else None
        super().__init__(scope, path)
        with closing(self._connect()) as db, db:
            if self.url:
                db.execute("SELECT pg_advisory_xact_lock(98249958)")
            db.execute("""
                CREATE TABLE IF NOT EXISTS workspace_records (
                    scope TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    revision INTEGER NOT NULL, payload TEXT NOT NULL,
                    PRIMARY KEY (scope, kind, id)
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS workspace_records_date
                ON workspace_records (scope, kind, created_at DESC)
            """)
            db.execute("CREATE TABLE IF NOT EXISTS qorgan_migrations (version INTEGER PRIMARY KEY)")
            db.execute("INSERT INTO qorgan_migrations VALUES (1) ON CONFLICT DO NOTHING")

    def _connect(self):
        return PostgresConnection(self.url) if self.url else super()._connect()

    def add(self, kind, payload, *, identifier=None):
        record = {**payload, "id": identifier or uuid4().hex, "created_at": timestamp(), "revision": 1}
        with closing(self._connect()) as db, db:
            inserted = db.execute("""
                INSERT INTO workspace_records (scope, kind, id, created_at, updated_at, revision, payload)
                VALUES (?, ?, ?, ?, ?, 1, ?) ON CONFLICT DO NOTHING
            """, (self.scope, kind, record["id"], record["created_at"], record["created_at"],
                  json.dumps(record, ensure_ascii=False))).rowcount
        return record if inserted else None

    def records(self, kind):
        with closing(self._connect()) as db:
            rows = db.execute("""
                SELECT payload FROM workspace_records WHERE scope = ? AND kind = ?
                ORDER BY created_at DESC, id DESC
            """, (self.scope, kind)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def get(self, kind, identifier):
        with closing(self._connect()) as db:
            row = db.execute("SELECT payload FROM workspace_records WHERE scope = ? AND kind = ? AND id = ?",
                             (self.scope, kind, identifier)).fetchone()
        return json.loads(row[0]) if row else None

    def revise(self, kind, record, changes):
        now = timestamp()
        updated = {**record, **changes, "id": record["id"], "created_at": record["created_at"],
                   "updated_at": now, "revision": record["revision"] + 1}
        with closing(self._connect()) as db, db:
            changed = db.execute("""
                UPDATE workspace_records SET updated_at = ?, revision = ?, payload = ?
                WHERE scope = ? AND kind = ? AND id = ? AND revision = ?
            """, (now, updated["revision"], json.dumps(updated, ensure_ascii=False), self.scope,
                  kind, record["id"], record["revision"])).rowcount
        if not changed:
            raise ValueError("This record changed. Reload the page and retry.")
        return updated

    def link_inspection(self, report, project_id, source_type):
        updated = {**report, "project_id": project_id, "source_type": source_type}
        with closing(self._connect()) as db, db:
            self._save_report(db, updated)
            db.execute("UPDATE inspections SET report = ? WHERE scope = ? AND id = ?",
                       (json.dumps(updated, ensure_ascii=False), self.scope, report["inspection_id"]))
        return updated
