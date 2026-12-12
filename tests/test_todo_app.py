"""Unit and HTTP API integration tests for python-todo-list."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from todo_app.database import TodoDatabase
from todo_app.server import create_server


class TestTodoDatabase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        self.db = TodoDatabase(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_crud_and_subtasks(self) -> None:
        task = self.db.create_task(
            {
                "title": "Build portfolio",
                "description": "Finish all 8 projects",
                "priority": "high",
                "category": "Work",
                "tags": "#Python, web, python",
                "subtasks": ["Design schema", "Write tests"],
            }
        )
        self.assertEqual(task["title"], "Build portfolio")
        self.assertEqual(task["tags"], ["python", "web"])
        self.assertEqual(len(task["subtasks"]), 2)

        sub_id = task["subtasks"][0]["id"]
        toggled_sub = self.db.toggle_subtask(sub_id)
        self.assertIsNotNone(toggled_sub)
        self.assertTrue(toggled_sub["completed"])

        updated = self.db.update_task(task["id"], {"priority": "urgent"})
        self.assertIsNotNone(updated)
        self.assertEqual(updated["priority"], "urgent")

        self.assertTrue(self.db.delete_task(task["id"]))
        self.assertIsNone(self.db.get_task(task["id"]))

    def test_recurring_task_creates_next_occurrence(self) -> None:
        due = "2026-12-12T09:00"
        task = self.db.create_task(
            {
                "title": "Daily standup",
                "due_date": due,
                "reminder_at": "2026-12-12T08:50",
                "recurrence": "daily",
                "subtasks": ["Share yesterday", "Share today"],
            }
        )
        # Complete first subtask on original
        self.db.toggle_subtask(task["subtasks"][0]["id"])

        result = self.db.toggle_task(task["id"])
        self.assertIsNotNone(result)
        self.assertTrue(result["task"]["completed"])
        nxt = result["next_occurrence"]
        self.assertIsNotNone(nxt)
        self.assertFalse(nxt["completed"])
        self.assertEqual(nxt["due_date"], "2026-12-13T09:00")
        self.assertEqual(nxt["reminder_at"], "2026-12-13T08:50")
        self.assertEqual(nxt["recurrence"], "daily")
        # Subtasks reset on next occurrence
        self.assertTrue(all(not s["completed"] for s in nxt["subtasks"]))

    def test_search_filters_reminders_and_backup(self) -> None:
        past = (datetime.now() - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
        t1 = self.db.create_task(
            {
                "title": "Pay electricity bill",
                "priority": "urgent",
                "category": "Finance",
                "tags": ["bills", "home"],
                "due_date": past,
                "reminder_at": past,
            }
        )
        self.db.create_task({"title": "Read a book", "priority": "low", "tags": ["relax"]})

        overdue = self.db.list_tasks(status="overdue")
        self.assertEqual(len(overdue), 1)
        self.assertEqual(overdue[0]["id"], t1["id"])

        by_tag = self.db.list_tasks(tag="bills")
        self.assertEqual(len(by_tag), 1)

        due_rems = self.db.due_reminders()
        self.assertEqual(len(due_rems), 1)
        self.db.snooze_reminder(t1["id"], minutes=30)
        self.assertEqual(len(self.db.due_reminders()), 0)

        exported = self.db.export_data()
        db2 = TodoDatabase(Path(self.tmp.name) / "restored.db")
        summary = db2.import_data(exported)
        self.assertEqual(summary["tasks"], 2)


class TestTodoHTTPAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.server = create_server(
            host="127.0.0.1", port=0, db_path=Path(self.tmp.name) / "api.db"
        )
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def _request(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = Request(
            f"{self.base}{path}",
            data=data,
            method=method,
            headers={"Content-Type": "application/json"} if data else {},
        )
        with urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_full_http_lifecycle(self) -> None:
        # Static UI loads
        with urlopen(f"{self.base}/") as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("TaskFlow", resp.read().decode("utf-8"))

        # Create task
        status, created = self._request(
            "POST",
            "/api/tasks",
            {"title": "Ship To-Do App", "priority": "high", "tags": ["launch"]},
        )
        self.assertEqual(status, 201)
        tid = created["id"]

        # Add subtask
        status, sub = self._request("POST", f"/api/tasks/{tid}/subtasks", {"title": "Push repo"})
        self.assertEqual(status, 201)
        self.assertEqual(sub["title"], "Push repo")

        # Stats
        status, stats = self._request("GET", "/api/stats")
        self.assertEqual(status, 200)
        self.assertEqual(stats["total"], 1)
        self.assertEqual(stats["active"], 1)

        # Toggle complete
        status, toggled = self._request("POST", f"/api/tasks/{tid}/toggle")
        self.assertEqual(status, 200)
        self.assertTrue(toggled["task"]["completed"])

        # Clear completed
        status, cleared = self._request("POST", "/api/tasks/clear-completed")
        self.assertEqual(status, 200)
        self.assertEqual(cleared["deleted"], 1)

        # 404 check
        with self.assertRaises(HTTPError) as ctx:
            self._request("GET", f"/api/tasks/{tid}")
        self.assertEqual(ctx.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
