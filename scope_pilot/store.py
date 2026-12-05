"""SQLite persistence for projects, estimates, and time entries."""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .economics import forecast
from .models import (
    Estimate,
    PHASE_LABELS,
    ProjectStatus,
    ROLE_LABELS,
)
from .rates import RateCard


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: str | Path) -> sqlite3.Connection:
    database = Path(path)
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db(path: str | Path) -> None:
    with connect(path) as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                client TEXT NOT NULL,
                budget REAL NOT NULL CHECK (budget > 0),
                currency TEXT NOT NULL DEFAULT 'USD',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS estimates (
                project_id TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
                payload TEXT NOT NULL,
                total_hours REAL NOT NULL,
                total_cost REAL NOT NULL,
                total_price REAL NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS time_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                phase TEXT NOT NULL,
                role TEXT NOT NULL,
                hours REAL NOT NULL CHECK (hours > 0),
                note TEXT NOT NULL DEFAULT '',
                logged_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS time_entries_project
                ON time_entries (project_id, logged_at);
            """
        )


def make_project_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40]
    suffix = uuid.uuid4().hex[:6]
    return f"{slug or 'project'}-{suffix}"


def create_project(
    path: str | Path,
    *,
    name: str,
    client: str,
    budget: float,
    currency: str = "USD",
    project_id: Optional[str] = None,
) -> dict[str, object]:
    if not name.strip() or not client.strip():
        raise ValueError("Project name and client are required")
    if budget <= 0:
        raise ValueError("Budget must be positive")
    identifier = project_id or make_project_id(name)
    init_db(path)
    with connect(path) as db:
        db.execute(
            """
            INSERT INTO projects (id, name, client, budget, currency, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (identifier, name.strip(), client.strip(), float(budget), currency.upper(), _now()),
        )
    return get_project(path, identifier)  # type: ignore[return-value]


def get_project(path: str | Path, project_id: str) -> Optional[dict[str, object]]:
    try:
        with connect(path) as db:
            row = db.execute(
                "SELECT * FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
    except sqlite3.OperationalError:
        return None
    return dict(row) if row else None


def list_projects(path: str | Path) -> list[dict[str, object]]:
    with connect(path) as db:
        rows = db.execute(
            "SELECT * FROM projects ORDER BY created_at DESC, id"
        ).fetchall()
    return [dict(row) for row in rows]


def save_estimate(path: str | Path, project_id: str, estimate: Estimate) -> None:
    if not get_project(path, project_id):
        raise ValueError("Project does not exist")
    with connect(path) as db:
        db.execute(
            """
            INSERT INTO estimates
                (project_id, payload, total_hours, total_cost, total_price, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (project_id) DO UPDATE SET
                payload = excluded.payload,
                total_hours = excluded.total_hours,
                total_cost = excluded.total_cost,
                total_price = excluded.total_price,
                created_at = excluded.created_at
            """,
            (
                project_id,
                estimate.model_dump_json(),
                estimate.total_hours,
                estimate.total_cost,
                estimate.total_price,
                _now(),
            ),
        )


def get_estimate(path: str | Path, project_id: str) -> Optional[Estimate]:
    with connect(path) as db:
        row = db.execute(
            "SELECT payload FROM estimates WHERE project_id = ?", (project_id,)
        ).fetchone()
    if not row:
        return None
    return Estimate.model_validate(json.loads(row["payload"]))


def log_time(
    path: str | Path,
    *,
    project_id: str,
    phase: str,
    role: str,
    hours: float,
    note: str = "",
    logged_at: Optional[str] = None,
) -> dict[str, object]:
    if phase not in PHASE_LABELS:
        raise ValueError(f"Unknown phase: {phase}")
    if role not in ROLE_LABELS:
        raise ValueError(f"Unknown role: {role}")
    if hours <= 0:
        raise ValueError("Hours must be positive")
    if not get_project(path, project_id):
        raise ValueError("Project does not exist")
    timestamp = logged_at or _now()
    with connect(path) as db:
        cursor = db.execute(
            """
            INSERT INTO time_entries
                (project_id, phase, role, hours, note, logged_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (project_id, phase, role, round(float(hours), 2), note.strip(), timestamp),
        )
        entry_id = cursor.lastrowid
    return {
        "id": entry_id,
        "project_id": project_id,
        "phase": phase,
        "role": role,
        "hours": round(float(hours), 2),
        "note": note.strip(),
        "logged_at": timestamp,
    }


def list_entries(path: str | Path, project_id: str) -> list[dict[str, object]]:
    with connect(path) as db:
        rows = db.execute(
            """
            SELECT * FROM time_entries
            WHERE project_id = ?
            ORDER BY logged_at, id
            """,
            (project_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def project_status(
    path: str | Path, project_id: str, rate_card: RateCard
) -> ProjectStatus:
    project = get_project(path, project_id)
    if not project:
        raise ValueError("Project does not exist")
    estimate = get_estimate(path, project_id)
    entries = list_entries(path, project_id)
    return forecast(
        project_id=project_id,
        name=str(project["name"]),
        client=str(project["client"]),
        budget=float(project["budget"]),
        currency=str(project["currency"]),
        estimate=estimate,
        entries=entries,
        rate_card=rate_card,
    )


def all_statuses(path: str | Path, rate_card: RateCard) -> list[ProjectStatus]:
    return [project_status(path, str(project["id"]), rate_card) for project in list_projects(path)]
