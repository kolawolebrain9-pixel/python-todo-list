"""Pytest unit and FastAPI integration tests for Paperline (python-todo-list)."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from todo_app.api import create_app
from todo_app.database import TodoDatabase
from todo_app.nlp import parse_quick_input


def test_nlp_quick_input_variants() -> None:
    ref = datetime(2026, 12, 17, 10, 0)  # Thursday

    r1 = parse_quick_input("Pay rent tomorrow 5pm !high #finance #home every month", now=ref)
    assert r1["title"] == "Pay rent"
    assert r1["due_date"] == "2026-12-18T17:00"
    assert r1["priority"] == "high"
    assert r1["tags"] == ["finance", "home"]
    assert r1["recurrence"] == "monthly"

    r2 = parse_quick_input("Call dentist today 2:30pm p1 @Health", now=ref)
    assert r2["title"] == "Call dentist"
    assert r2["due_date"] == "2026-12-17T14:30"
    assert r2["priority"] == "urgent"
    assert r2["category"] == "Health"

    r3 = parse_quick_input("Weekly team sync next monday 09:00 weekly", now=ref)
    assert r3["title"] == "Weekly team sync"
    assert r3["due_date"] == "2026-12-21T09:00"
    assert r3["recurrence"] == "weekly"

    r4 = parse_quick_input("Renew passport in 3 days !low", now=ref)
    assert r4["title"] == "Renew passport"
    assert r4["due_date"] == "2026-12-20T17:00"
    assert r4["priority"] == "low"

    r5 = parse_quick_input("Ship release Dec 25 9:15am", now=ref)
    assert r5["title"] == "Ship release"
    assert r5["due_date"] == "2026-12-25T09:15"

    r6 = parse_quick_input("Evening stretch daily", now=ref)
    assert r6["due_date"] == "2026-12-17T18:00"
    assert r6["recurrence"] == "daily"

    r7 = parse_quick_input("Submit tax form 2027-01-15", now=ref)
    assert r7["due_date"] == "2027-01-15T17:00"


def test_legacy_schema_migration(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_file))
    conn.executescript(
        """
        CREATE TABLE categories (id INTEGER PRIMARY KEY, name TEXT UNIQUE, color TEXT);
        CREATE TABLE tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            completed INTEGER NOT NULL DEFAULT 0,
            priority TEXT NOT NULL DEFAULT 'medium',
            category TEXT NOT NULL DEFAULT 'General',
            tags TEXT NOT NULL DEFAULT '[]',
            due_date TEXT,
            reminder_at TEXT,
            reminder_dismissed INTEGER NOT NULL DEFAULT 0,
            recurrence TEXT NOT NULL DEFAULT 'none',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            completed_at TEXT
        );
        INSERT INTO tasks (title, completed, created_at, updated_at)
        VALUES ('Migrated task', 1, '2026-12-01T10:00:00', '2026-12-01T10:00:00');
        """
    )
    conn.close()

    db = TodoDatabase(db_file)
    tasks = db.list_tasks(status="all")
    assert len(tasks) == 1
    assert tasks[0]["status"] == "done"
    assert tasks[0]["position"] == 100.0


def test_fastapi_full_workflow(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "api.db")
    client = TestClient(app)

    # Static UI & OpenAPI docs
    assert client.get("/").status_code == 200
    assert "Paperline" in client.get("/").text
    assert client.get("/openapi.json").status_code == 200

    # Quick natural-language capture
    q_res = client.post(
        "/api/tasks/quick",
        json={"text": "Review PR tomorrow 4pm !high #engineering @Work"},
    )
    assert q_res.status_code == 201
    created = q_res.json()["task"]
    tid = created["id"]
    assert created["title"] == "Review PR"
    assert created["priority"] == "high"
    assert created["category"] == "Work"
    assert created["tags"] == ["engineering"]

    # Subtasks
    sub = client.post(f"/api/tasks/{tid}/subtasks", json={"title": "Check unit tests"})
    assert sub.status_code == 201
    sid = sub.json()["id"]
    assert client.post(f"/api/subtasks/{sid}/toggle").json()["completed"] is True

    # Kanban reorder & status update
    reord = client.post(
        "/api/tasks/reorder",
        json={"items": [{"id": tid, "position": 50.0, "status": "in_progress"}]},
    )
    assert reord.status_code == 200
    fetched = client.get(f"/api/tasks/{tid}").json()
    assert fetched["status"] == "in_progress"
    assert fetched["completed"] is False

    # Soft delete + Undo restore
    assert client.delete(f"/api/tasks/{tid}").status_code == 200
    assert client.get(f"/api/tasks/{tid}").status_code == 404
    restored = client.post(f"/api/tasks/{tid}/restore")
    assert restored.status_code == 200
    assert restored.json()["task"]["title"] == "Review PR"

    # Recurring task completion spawns next occurrence
    rec = client.post(
        "/api/tasks",
        json={
            "title": "Standup",
            "due_date": "2026-12-17T09:00",
            "recurrence": "daily",
            "subtasks": ["Prep notes"],
        },
    ).json()
    toggled = client.post(f"/api/tasks/{rec['id']}/toggle").json()
    assert toggled["task"]["completed"] is True
    assert toggled["task"]["status"] == "done"
    nxt = toggled["next_occurrence"]
    assert nxt is not None
    assert nxt["due_date"] == "2026-12-18T09:00"
    assert nxt["subtasks"][0]["completed"] is False

    # Demo seed + reminders + export/import
    seeded = client.post("/api/demo-seed")
    assert seeded.status_code == 201
    assert seeded.json()["created"] == 5

    past = (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
    rem_task = client.post("/api/tasks", json={"title": "Alert me", "reminder_at": past}).json()
    assert len(client.get("/api/reminders/due").json()["reminders"]) == 1
    client.post(f"/api/tasks/{rem_task['id']}/reminder/snooze", json={"minutes": 30})
    assert len(client.get("/api/reminders/due").json()["reminders"]) == 0

    exported = client.get("/api/export").json()
    assert len(exported["tasks"]) >= 7
