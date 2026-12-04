from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

from scripts.fetch_model import ROOT
from src.reports import report_json
from src.risks import STATUSES, RiskIssue


class InspectionStore:
    def __init__(self, scope: str, path: Path | None = None):
        self.scope = scope
        self.path = path or Path(os.getenv("SITEGUARD_DB", str(ROOT / "data" / "inspections.sqlite3")))
        if not getattr(self, "url", None):
            self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            if getattr(self, "url", None):
                db.execute("SELECT pg_advisory_xact_lock(98249958)")
            db.execute("""
                CREATE TABLE IF NOT EXISTS inspections (
                    scope TEXT NOT NULL,
                    id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    report TEXT NOT NULL,
                    PRIMARY KEY (scope, id)
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS inspections_scope_date ON inspections(scope, created_at DESC)")
            db.execute("""
                CREATE TABLE IF NOT EXISTS risk_issues (
                    scope TEXT NOT NULL,
                    id TEXT NOT NULL,
                    description TEXT NOT NULL,
                    category TEXT NOT NULL,
                    severity INTEGER NOT NULL CHECK (severity BETWEEN 1 AND 5),
                    likelihood INTEGER NOT NULL CHECK (likelihood BETWEEN 1 AND 5),
                    exposure INTEGER NOT NULL CHECK (exposure BETWEEN 1 AND 5),
                    status TEXT NOT NULL,
                    due_date TEXT NOT NULL,
                    PRIMARY KEY (scope, id)
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS safety_incidents (
                    scope TEXT NOT NULL,
                    id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    resolved_at TEXT,
                    incident TEXT NOT NULL,
                    PRIMARY KEY (scope, id)
                )
            """)

    def _connect(self):
        return sqlite3.connect(self.path, timeout=10)

    def save(self, report: dict) -> None:
        with closing(self._connect()) as db, db:
            self._save_report(db, report)

    def _save_report(self, db, report):
        db.execute(
            "INSERT INTO inspections (scope, id, created_at, report) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
            (self.scope, report["inspection_id"], report["created_at"], report_json(report)),
        )

    def list(self) -> list[dict]:
        tie_breaker = "id" if getattr(self, "url", None) else "rowid"
        with closing(self._connect()) as db:
            rows = db.execute(
                f"SELECT report FROM inspections WHERE scope = ? ORDER BY created_at DESC, {tie_breaker} DESC",
                (self.scope,),
            ).fetchall()
        return [json.loads(row[0]) for row in rows]

    def get_inspection(self, inspection_id: str) -> dict | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT report FROM inspections WHERE scope = ? AND id = ?",
                             (self.scope, inspection_id)).fetchone()
        return json.loads(row[0]) if row else None

    def delete(self, inspection_id: str) -> None:
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM inspections WHERE scope = ? AND id = ?", (self.scope, inspection_id))

    def add_risk(self, issue: RiskIssue) -> None:
        with closing(self._connect()) as db, db:
            db.execute("""
                INSERT INTO risk_issues (scope, id, description, category, severity, likelihood, exposure, status, due_date)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (self.scope, issue.id, issue.description, issue.category, issue.severity, issue.likelihood,
                  issue.exposure, issue.status, issue.due_date.isoformat()))

    def risks(self) -> list[RiskIssue]:
        with closing(self._connect()) as db:
            rows = db.execute("""
                SELECT id, description, category, severity, likelihood, exposure, status, due_date
                FROM risk_issues WHERE scope = ? ORDER BY severity * likelihood * exposure DESC, due_date, id
            """, (self.scope,)).fetchall()
        return [RiskIssue(*row[:-1], date.fromisoformat(row[-1])) for row in rows]

    def set_risk_status(self, issue_id: str, status: str) -> None:
        if status not in STATUSES:
            raise ValueError("Select a valid inspection status.")
        with closing(self._connect()) as db, db:
            db.execute("UPDATE risk_issues SET status = ? WHERE scope = ? AND id = ?", (status, self.scope, issue_id))

    def record_incident(self, report: dict, incident: dict) -> bool:
        with closing(self._connect()) as db, db:
            saved = db.execute("""
                INSERT INTO safety_incidents (scope, id, created_at, incident) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING
            """, (self.scope, incident["id"], incident["created_at"], report_json(incident))).rowcount
            if saved:
                self._save_report(db, report)
        return bool(saved)

    def incidents(self) -> list[dict]:
        with closing(self._connect()) as db:
            rows = db.execute("""
                SELECT incident, resolved_at FROM safety_incidents
                WHERE scope = ? ORDER BY created_at DESC, id DESC
            """, (self.scope,)).fetchall()
        return [dict(json.loads(data), resolved_at=resolved_at, status="Resolved" if resolved_at else "Active")
                for data, resolved_at in rows]

    def confirm_incident(self, identifier: str, reviewer: str) -> bool:
        if not reviewer.strip():
            raise ValueError("Enter the reviewer name.")
        with closing(self._connect()) as db, db:
            row = db.execute("""
                SELECT incident FROM safety_incidents WHERE scope = ? AND id = ? AND resolved_at IS NULL
            """, (self.scope, identifier)).fetchone()
            if not row:
                return False
            incident = json.loads(row[0])
            if incident.get("review_status") == "Confirmed":
                return False
            incident.update(review_status="Confirmed", reviewer=reviewer.strip(),
                            reviewed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
            updated = db.execute("""
                UPDATE safety_incidents SET incident = ?
                WHERE scope = ? AND id = ? AND incident = ? AND resolved_at IS NULL
            """, (report_json(incident), self.scope, identifier, row[0])).rowcount
            return bool(updated)

    def resolve_incident(self, identifier: str) -> None:
        timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with closing(self._connect()) as db, db:
            db.execute("""
                UPDATE safety_incidents SET resolved_at = ? WHERE scope = ? AND id = ? AND resolved_at IS NULL
            """, (timestamp, self.scope, identifier))
