"""SQLite storage layer for Paperline To-Do List with schema migration, Kanban status, ordering & soft-delete Undo."""

from __future__ import annotations

import calendar
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

VALID_PRIORITIES = ("low", "medium", "high", "urgent")
VALID_RECURRENCES = ("none", "daily", "weekly", "monthly")
VALID_STATUSES = ("todo", "in_progress", "done")

DEFAULT_CATEGORIES = [
    ("General", "#78716C"),
    ("Work", "#D94E2A"),
    ("Personal", "#2F6F4E"),
    ("Study", "#B45309"),
    ("Health", "#9F1239"),
]

PRIORITY_ORDER_SQL = """
CASE priority
    WHEN 'urgent' THEN 1
    WHEN 'high' THEN 2
    WHEN 'medium' THEN 3
    WHEN 'low' THEN 4
    ELSE 5
END
"""


def _now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def _normalize_tags(raw_tags: Any) -> list[str]:
    if raw_tags is None:
        return []
    if isinstance(raw_tags, str):
        parts = raw_tags.split(",")
    elif isinstance(raw_tags, list):
        parts = [str(item) for item in raw_tags]
    else:
        return []

    seen: set[str] = set()
    cleaned: list[str] = []
    for part in parts:
        tag = part.strip().lstrip("#").lower()
        if tag and tag not in seen:
            seen.add(tag)
            cleaned.append(tag)
    return cleaned


def _advance_iso_datetime(iso_str: str | None, recurrence: str) -> str | None:
    if not iso_str:
        base = datetime.now().replace(second=0, microsecond=0)
    else:
        try:
            base = datetime.fromisoformat(iso_str)
        except ValueError:
            base = datetime.now().replace(second=0, microsecond=0)

    if recurrence == "daily":
        nxt = base + timedelta(days=1)
    elif recurrence == "weekly":
        nxt = base + timedelta(weeks=1)
    elif recurrence == "monthly":
        year = base.year + (base.month // 12)
        month = (base.month % 12) + 1
        last_day = calendar.monthrange(year, month)[1]
        nxt = base.replace(year=year, month=month, day=min(base.day, last_day))
    else:
        return iso_str

    return nxt.strftime("%Y-%m-%dT%H:%M")


class TodoDatabase:
    """Thread-safe SQLite database wrapper for tasks, subtasks, and categories."""

    def __init__(self, db_path: str | Path = "data/todo.db") -> None:
        self.db_path = Path(db_path)
        if str(db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS categories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    color TEXT NOT NULL DEFAULT '#D94E2A'
                );

                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    completed INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'todo',
                    position REAL NOT NULL DEFAULT 0,
                    priority TEXT NOT NULL DEFAULT 'medium',
                    category TEXT NOT NULL DEFAULT 'General',
                    tags TEXT NOT NULL DEFAULT '[]',
                    due_date TEXT,
                    reminder_at TEXT,
                    reminder_dismissed INTEGER NOT NULL DEFAULT 0,
                    recurrence TEXT NOT NULL DEFAULT 'none',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    completed_at TEXT,
                    deleted_at TEXT
                );

                CREATE TABLE IF NOT EXISTS subtasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    completed INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
                );
                """
            )
            # Migrate older databases lacking new columns
            existing_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(tasks)").fetchall()
            }
            if "status" not in existing_cols:
                conn.execute("ALTER TABLE tasks ADD COLUMN status TEXT NOT NULL DEFAULT 'todo'")
                conn.execute("UPDATE tasks SET status = CASE WHEN completed = 1 THEN 'done' ELSE 'todo' END")
            if "position" not in existing_cols:
                conn.execute("ALTER TABLE tasks ADD COLUMN position REAL NOT NULL DEFAULT 0")
                conn.execute("UPDATE tasks SET position = id * 100.0")
            if "deleted_at" not in existing_cols:
                conn.execute("ALTER TABLE tasks ADD COLUMN deleted_at TEXT")

            conn.executescript(
                """
                CREATE INDEX IF NOT EXISTS idx_tasks_completed ON tasks(completed);
                CREATE INDEX IF NOT EXISTS idx_tasks_due_date ON tasks(due_date);
                CREATE INDEX IF NOT EXISTS idx_tasks_priority ON tasks(priority);
                CREATE INDEX IF NOT EXISTS idx_tasks_category ON tasks(category);
                CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
                CREATE INDEX IF NOT EXISTS idx_tasks_deleted ON tasks(deleted_at);
                CREATE INDEX IF NOT EXISTS idx_subtasks_task_id ON subtasks(task_id);
                """
            )
            for name, color in DEFAULT_CATEGORIES:
                conn.execute(
                    "INSERT OR IGNORE INTO categories (name, color) VALUES (?, ?)",
                    (name, color),
                )

    def _serialize_task(
        self, row: sqlite3.Row, subtasks: list[dict[str, Any]]
    ) -> dict[str, Any]:
        tags = json.loads(row["tags"]) if row["tags"] else []
        due_date = row["due_date"]
        now = datetime.now()
        is_overdue = False
        is_due_today = False

        if due_date:
            try:
                due_dt = datetime.fromisoformat(due_date)
                is_due_today = due_dt.date() == now.date()
                if not row["completed"] and due_dt < now:
                    is_overdue = True
            except ValueError:
                pass

        return {
            "id": row["id"],
            "title": row["title"],
            "description": row["description"],
            "completed": bool(row["completed"]),
            "status": row["status"],
            "position": row["position"],
            "priority": row["priority"],
            "category": row["category"],
            "tags": tags,
            "due_date": due_date,
            "reminder_at": row["reminder_at"],
            "reminder_dismissed": bool(row["reminder_dismissed"]),
            "recurrence": row["recurrence"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "completed_at": row["completed_at"],
            "deleted_at": row["deleted_at"],
            "is_overdue": is_overdue,
            "is_due_today": is_due_today,
            "subtasks": subtasks,
        }

    def _load_subtasks_map(
        self, conn: sqlite3.Connection, task_ids: list[int]
    ) -> dict[int, list[dict[str, Any]]]:
        if not task_ids:
            return {}
        placeholders = ",".join("?" for _ in task_ids)
        rows = conn.execute(
            f"SELECT id, task_id, title, completed FROM subtasks WHERE task_id IN ({placeholders}) ORDER BY id ASC",
            task_ids,
        ).fetchall()
        mapping: dict[int, list[dict[str, Any]]] = {tid: [] for tid in task_ids}
        for r in rows:
            mapping[r["task_id"]].append(
                {
                    "id": r["id"],
                    "task_id": r["task_id"],
                    "title": r["title"],
                    "completed": bool(r["completed"]),
                }
            )
        return mapping

    # ── Categories ──────────────────────────────────────────────────────────

    def list_categories(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.id, c.name, c.color,
                       COUNT(t.id) AS task_count
                FROM categories c
                LEFT JOIN tasks t
                  ON LOWER(t.category) = LOWER(c.name)
                 AND t.completed = 0
                 AND t.deleted_at IS NULL
                GROUP BY c.id
                ORDER BY c.id ASC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def create_category(self, name: str, color: str = "#D94E2A") -> dict[str, Any]:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Category name cannot be empty.")
        clean_color = color.strip() or "#D94E2A"
        with self._connect() as conn:
            try:
                cur = conn.execute(
                    "INSERT INTO categories (name, color) VALUES (?, ?)",
                    (clean_name, clean_color),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"Category '{clean_name}' already exists.") from exc
            return {
                "id": cur.lastrowid,
                "name": clean_name,
                "color": clean_color,
                "task_count": 0,
            }

    def delete_category(self, category_id: int) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT name FROM categories WHERE id = ?", (category_id,)
            ).fetchone()
            if not row:
                return False
            if row["name"].lower() == "general":
                raise ValueError("Cannot delete the default 'General' category.")
            conn.execute(
                "UPDATE tasks SET category = 'General' WHERE LOWER(category) = LOWER(?)",
                (row["name"],),
            )
            conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
            return True

    # ── Tasks ───────────────────────────────────────────────────────────────

    def list_tasks(
        self,
        *,
        status: str = "all",
        priority: str | None = None,
        category: str | None = None,
        tag: str | None = None,
        search: str | None = None,
        sort: str = "manual",
    ) -> list[dict[str, Any]]:
        clauses: list[str] = ["deleted_at IS NULL"]
        params: list[Any] = []
        now_dt = datetime.now()
        now_str = now_dt.strftime("%Y-%m-%dT%H:%M")
        today_prefix = now_dt.strftime("%Y-%m-%d")
        today_end = f"{today_prefix}T23:59"

        if status == "active":
            clauses.append("completed = 0")
        elif status in ("completed", "logbook"):
            clauses.append("completed = 1")
        elif status == "overdue":
            clauses.append("completed = 0 AND due_date IS NOT NULL AND due_date < ?")
            params.append(now_str)
        elif status == "today":
            # Today includes due today + overdue active items (Things 3 "Today" pattern)
            clauses.append(
                "(completed = 0 AND due_date IS NOT NULL AND due_date <= ?) "
                "OR (completed = 1 AND completed_at IS NOT NULL AND completed_at LIKE ?)"
            )
            params.extend([today_end, f"{today_prefix}%"])
        elif status == "inbox":
            clauses.append("completed = 0 AND due_date IS NULL")
        elif status == "upcoming":
            clauses.append("completed = 0 AND due_date IS NOT NULL")
        elif status == "recurring":
            clauses.append("recurrence != 'none'")
        elif status == "board":
            pass  # returns all non-deleted tasks across todo / in_progress / done

        if priority and priority in VALID_PRIORITIES:
            clauses.append("priority = ?")
            params.append(priority)

        if category and category.lower() != "all":
            clauses.append("LOWER(category) = LOWER(?)")
            params.append(category)

        if search and search.strip():
            like = f"%{search.strip()}%"
            clauses.append(
                "(title LIKE ? OR description LIKE ? OR category LIKE ? OR tags LIKE ?)"
            )
            params.extend([like, like, like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}"

        if sort == "due_date":
            order_sql = "ORDER BY completed ASC, CASE WHEN due_date IS NULL THEN 1 ELSE 0 END, due_date ASC, position ASC"
        elif sort == "priority":
            order_sql = f"ORDER BY completed ASC, {PRIORITY_ORDER_SQL}, CASE WHEN due_date IS NULL THEN 1 ELSE 0 END, due_date ASC"
        elif sort == "created":
            order_sql = "ORDER BY created_at DESC, id DESC"
        elif sort == "title":
            order_sql = "ORDER BY completed ASC, LOWER(title) ASC"
        elif sort == "smart":
            order_sql = f"ORDER BY completed ASC, CASE WHEN due_date IS NULL THEN 1 ELSE 0 END, due_date ASC, {PRIORITY_ORDER_SQL}, position ASC"
        else:  # manual
            order_sql = "ORDER BY completed ASC, position ASC, id DESC"

        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM tasks {where_sql} {order_sql}", params
            ).fetchall()
            task_ids = [r["id"] for r in rows]
            subtasks_map = self._load_subtasks_map(conn, task_ids)
            tasks = [
                self._serialize_task(r, subtasks_map.get(r["id"], [])) for r in rows
            ]

        if tag and tag.strip():
            target_tag = tag.strip().lstrip("#").lower()
            tasks = [t for t in tasks if target_tag in t["tags"]]

        return tasks

    def get_task(self, task_id: int, include_deleted: bool = False) -> dict[str, Any] | None:
        with self._connect() as conn:
            if include_deleted:
                row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM tasks WHERE id = ? AND deleted_at IS NULL", (task_id,)
                ).fetchone()
            if not row:
                return None
            subtasks_map = self._load_subtasks_map(conn, [task_id])
            return self._serialize_task(row, subtasks_map.get(task_id, []))

    def create_task(self, data: dict[str, Any]) -> dict[str, Any]:
        title = str(data.get("title", "")).strip()
        if not title:
            raise ValueError("Task title is required.")

        description = str(data.get("description", "")).strip()
        priority = str(data.get("priority", "medium")).lower()
        if priority not in VALID_PRIORITIES:
            raise ValueError(f"Priority must be one of: {', '.join(VALID_PRIORITIES)}.")

        recurrence = str(data.get("recurrence", "none")).lower()
        if recurrence not in VALID_RECURRENCES:
            raise ValueError(
                f"Recurrence must be one of: {', '.join(VALID_RECURRENCES)}."
            )

        completed = bool(data.get("completed"))
        status = str(data.get("status", "done" if completed else "todo")).lower()
        if status not in VALID_STATUSES:
            raise ValueError(f"Status must be one of: {', '.join(VALID_STATUSES)}.")
        if status == "done":
            completed = True
        elif completed:
            status = "done"

        category = str(data.get("category", "General")).strip() or "General"
        tags = _normalize_tags(data.get("tags"))
        due_date = str(data.get("due_date") or "").strip() or None
        reminder_at = str(data.get("reminder_at") or "").strip() or None
        now = _now_iso()
        completed_at = now if completed else None
        subtask_items = data.get("subtasks") or []

        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO categories (name, color) VALUES (?, ?)",
                (category, "#D94E2A"),
            )
            min_pos = conn.execute(
                "SELECT COALESCE(MIN(position), 100.0) FROM tasks WHERE deleted_at IS NULL"
            ).fetchone()[0]
            position = float(min_pos) - 10.0

            cur = conn.execute(
                """
                INSERT INTO tasks (
                    title, description, completed, status, position, priority, category, tags,
                    due_date, reminder_at, reminder_dismissed, recurrence,
                    created_at, updated_at, completed_at, deleted_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, NULL)
                """,
                (
                    title,
                    description,
                    int(completed),
                    status,
                    position,
                    priority,
                    category,
                    json.dumps(tags),
                    due_date,
                    reminder_at,
                    recurrence,
                    now,
                    now,
                    completed_at,
                ),
            )
            task_id = cur.lastrowid
            for item in subtask_items:
                st_title = (
                    str(item.get("title", "")).strip()
                    if isinstance(item, dict)
                    else str(item).strip()
                )
                st_done = 1 if (isinstance(item, dict) and item.get("completed")) else 0
                if st_title:
                    conn.execute(
                        "INSERT INTO subtasks (task_id, title, completed) VALUES (?, ?, ?)",
                        (task_id, st_title, st_done),
                    )

        task = self.get_task(task_id)
        assert task is not None
        return task

    def update_task(self, task_id: int, data: dict[str, Any]) -> dict[str, Any] | None:
        existing = self.get_task(task_id)
        if not existing:
            return None

        title = str(data["title"]).strip() if "title" in data and data["title"] is not None else existing["title"]
        if not title:
            raise ValueError("Task title cannot be empty.")

        description = (
            str(data["description"]).strip()
            if "description" in data and data["description"] is not None
            else existing["description"]
        )

        priority = (
            str(data["priority"]).lower()
            if "priority" in data and data["priority"] is not None
            else existing["priority"]
        )
        if priority not in VALID_PRIORITIES:
            raise ValueError(f"Priority must be one of: {', '.join(VALID_PRIORITIES)}.")

        recurrence = (
            str(data["recurrence"]).lower()
            if "recurrence" in data and data["recurrence"] is not None
            else existing["recurrence"]
        )
        if recurrence not in VALID_RECURRENCES:
            raise ValueError(
                f"Recurrence must be one of: {', '.join(VALID_RECURRENCES)}."
            )

        category = (
            (str(data["category"]).strip() or "General")
            if "category" in data and data["category"] is not None
            else existing["category"]
        )
        tags = (
            _normalize_tags(data["tags"])
            if "tags" in data and data["tags"] is not None
            else existing["tags"]
        )
        due_date = (
            (str(data["due_date"]).strip() or None)
            if "due_date" in data
            else existing["due_date"]
        )
        reminder_at = (
            (str(data["reminder_at"]).strip() or None)
            if "reminder_at" in data
            else existing["reminder_at"]
        )

        if "reminder_dismissed" in data and data["reminder_dismissed"] is not None:
            reminder_dismissed = 1 if data["reminder_dismissed"] else 0
        elif "reminder_at" in data and reminder_at != existing["reminder_at"]:
            reminder_dismissed = 0
        else:
            reminder_dismissed = int(existing["reminder_dismissed"])

        # Keep completed <-> status synchronized
        status = existing["status"]
        completed = existing["completed"]
        if "status" in data and data["status"] is not None:
            status = str(data["status"]).lower()
            if status not in VALID_STATUSES:
                raise ValueError(f"Status must be one of: {', '.join(VALID_STATUSES)}.")
            completed = status == "done"
        if "completed" in data and data["completed"] is not None:
            completed = bool(data["completed"])
            if completed:
                status = "done"
            elif status == "done":
                status = "todo"

        position = (
            float(data["position"])
            if "position" in data and data["position"] is not None
            else existing["position"]
        )

        now = _now_iso()
        completed_at = existing["completed_at"]
        if completed and not existing["completed"]:
            completed_at = now
        elif not completed:
            completed_at = None

        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO categories (name, color) VALUES (?, ?)",
                (category, "#D94E2A"),
            )
            conn.execute(
                """
                UPDATE tasks
                SET title = ?, description = ?, completed = ?, status = ?, position = ?,
                    priority = ?, category = ?, tags = ?, due_date = ?, reminder_at = ?,
                    reminder_dismissed = ?, recurrence = ?, updated_at = ?, completed_at = ?
                WHERE id = ?
                """,
                (
                    title,
                    description,
                    int(completed),
                    status,
                    position,
                    priority,
                    category,
                    json.dumps(tags),
                    due_date,
                    reminder_at,
                    reminder_dismissed,
                    recurrence,
                    now,
                    completed_at,
                    task_id,
                ),
            )

        return self.get_task(task_id)

    def toggle_task(self, task_id: int) -> dict[str, Any] | None:
        existing = self.get_task(task_id)
        if not existing:
            return None

        new_completed = not existing["completed"]
        updated = self.update_task(
            task_id,
            {"completed": new_completed, "status": "done" if new_completed else "todo"},
        )
        next_task = None

        if new_completed and existing["recurrence"] != "none":
            next_due = _advance_iso_datetime(
                existing["due_date"], existing["recurrence"]
            )
            next_reminder = (
                _advance_iso_datetime(
                    existing["reminder_at"], existing["recurrence"]
                )
                if existing["reminder_at"]
                else None
            )
            next_task = self.create_task(
                {
                    "title": existing["title"],
                    "description": existing["description"],
                    "priority": existing["priority"],
                    "category": existing["category"],
                    "tags": existing["tags"],
                    "due_date": next_due,
                    "reminder_at": next_reminder,
                    "recurrence": existing["recurrence"],
                    "subtasks": [
                        {"title": st["title"], "completed": False}
                        for st in existing["subtasks"]
                    ],
                }
            )
            updated = self.update_task(task_id, {"recurrence": "none"})

        return {"task": updated, "next_occurrence": next_task}

    def reorder_tasks(self, items: list[dict[str, Any]]) -> int:
        now = _now_iso()
        updated_count = 0
        with self._connect() as conn:
            for item in items:
                tid = int(item["id"])
                pos = float(item["position"])
                status = item.get("status")
                if status in VALID_STATUSES:
                    completed = 1 if status == "done" else 0
                    completed_at = now if completed else None
                    cur = conn.execute(
                        """
                        UPDATE tasks
                        SET position = ?, status = ?, completed = ?,
                            completed_at = CASE WHEN ? = 1 THEN COALESCE(completed_at, ?) ELSE NULL END,
                            updated_at = ?
                        WHERE id = ? AND deleted_at IS NULL
                        """,
                        (pos, status, completed, completed, completed_at, now, tid),
                    )
                else:
                    cur = conn.execute(
                        "UPDATE tasks SET position = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL",
                        (pos, now, tid),
                    )
                updated_count += cur.rowcount
        return updated_count

    def soft_delete_task(self, task_id: int) -> bool:
        now = _now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE tasks SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL",
                (now, task_id),
            )
            return cur.rowcount > 0

    def restore_task(self, task_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE tasks SET deleted_at = NULL WHERE id = ?", (task_id,)
            )
            if cur.rowcount == 0:
                return None
        return self.get_task(task_id)

    def delete_task(self, task_id: int) -> bool:
        return self.soft_delete_task(task_id)

    def clear_completed(self) -> int:
        now = _now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE tasks SET deleted_at = ? WHERE completed = 1 AND deleted_at IS NULL",
                (now,),
            )
            return cur.rowcount

    # ── Subtasks ────────────────────────────────────────────────────────────

    def add_subtask(self, task_id: int, title: str) -> dict[str, Any] | None:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Subtask title cannot be empty.")
        with self._connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM tasks WHERE id = ? AND deleted_at IS NULL", (task_id,)
            ).fetchone()
            if not exists:
                return None
            cur = conn.execute(
                "INSERT INTO subtasks (task_id, title, completed) VALUES (?, ?, 0)",
                (task_id, clean_title),
            )
            return {
                "id": cur.lastrowid,
                "task_id": task_id,
                "title": clean_title,
                "completed": False,
            }

    def toggle_subtask(self, subtask_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, task_id, title, completed FROM subtasks WHERE id = ?",
                (subtask_id,),
            ).fetchone()
            if not row:
                return None
            new_state = 0 if row["completed"] else 1
            conn.execute(
                "UPDATE subtasks SET completed = ? WHERE id = ?",
                (new_state, subtask_id),
            )
            return {
                "id": row["id"],
                "task_id": row["task_id"],
                "title": row["title"],
                "completed": bool(new_state),
            }

    def delete_subtask(self, subtask_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM subtasks WHERE id = ?", (subtask_id,))
            return cur.rowcount > 0

    # ── Reminders, Stats, Demo Seed, Backup ─────────────────────────────────

    def due_reminders(self) -> list[dict[str, Any]]:
        now_str = datetime.now().strftime("%Y-%m-%dT%H:%M")
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM tasks
                WHERE deleted_at IS NULL
                  AND completed = 0
                  AND reminder_dismissed = 0
                  AND reminder_at IS NOT NULL
                  AND reminder_at <= ?
                ORDER BY reminder_at ASC
                """,
                (now_str,),
            ).fetchall()
            task_ids = [r["id"] for r in rows]
            subtasks_map = self._load_subtasks_map(conn, task_ids)
            return [
                self._serialize_task(r, subtasks_map.get(r["id"], [])) for r in rows
            ]

    def snooze_reminder(self, task_id: int, minutes: int = 10) -> dict[str, Any] | None:
        new_time = (datetime.now() + timedelta(minutes=max(1, minutes))).strftime(
            "%Y-%m-%dT%H:%M"
        )
        return self.update_task(
            task_id, {"reminder_at": new_time, "reminder_dismissed": False}
        )

    def dismiss_reminder(self, task_id: int) -> dict[str, Any] | None:
        return self.update_task(task_id, {"reminder_dismissed": True})

    def get_stats(self) -> dict[str, Any]:
        tasks = self.list_tasks(status="all")
        today_tasks = self.list_tasks(status="today")
        today_done = sum(1 for t in today_tasks if t["completed"])
        today_total = len(today_tasks)

        total = len(tasks)
        completed = sum(1 for t in tasks if t["completed"])
        active = total - completed
        inbox = sum(1 for t in tasks if not t["completed"] and t["due_date"] is None)
        upcoming = sum(1 for t in tasks if not t["completed"] and t["due_date"] is not None)
        overdue = sum(1 for t in tasks if t["is_overdue"])
        due_today = sum(1 for t in tasks if t["is_due_today"] and not t["completed"])
        recurring = sum(1 for t in tasks if t["recurrence"] != "none")

        tag_counts: dict[str, int] = {}
        for t in tasks:
            if t["completed"]:
                continue
            for tag in t["tags"]:
                tag_counts[tag] = tag_counts.get(tag, 0) + 1

        top_tags = [
            {"name": name, "count": count}
            for name, count in sorted(
                tag_counts.items(), key=lambda kv: (-kv[1], kv[0])
            )
        ]

        return {
            "total": total,
            "active": active,
            "completed": completed,
            "inbox": inbox,
            "upcoming": upcoming,
            "overdue": overdue,
            "due_today": due_today,
            "today_total": today_total,
            "today_completed": today_done,
            "recurring": recurring,
            "completion_rate": round((today_done / today_total) * 100) if today_total else (round((completed / total) * 100) if total else 0),
            "tags": top_tags,
        }

    def seed_demo_tasks(self) -> list[dict[str, Any]]:
        """Create realistic sample tasks for a first-time user exploring the workspace."""
        now = datetime.now().replace(second=0, microsecond=0)
        today_pm = now.replace(hour=17, minute=0).strftime("%Y-%m-%dT%H:%M")
        today_noon = now.replace(hour=13, minute=0).strftime("%Y-%m-%dT%H:%M")
        tomorrow = (now + timedelta(days=1)).replace(hour=10, minute=0).strftime("%Y-%m-%dT%H:%M")
        next_week = (now + timedelta(days=4)).replace(hour=15, minute=0).strftime("%Y-%m-%dT%H:%M")

        samples = [
            {
                "title": "Finalize Q4 product roadmap notes",
                "description": "Summarize user feedback and share highlights before Friday sync.",
                "priority": "high",
                "status": "in_progress",
                "category": "Work",
                "tags": ["roadmap", "team"],
                "due_date": today_pm,
                "subtasks": [
                    {"title": "Review customer interviews", "completed": True},
                    {"title": "Draft 3 priority milestones", "completed": False},
                ],
            },
            {
                "title": "25-minute midday walk outside",
                "description": "Step away from screens and stretch.",
                "priority": "medium",
                "status": "todo",
                "category": "Health",
                "tags": ["wellness"],
                "due_date": today_noon,
                "recurrence": "daily",
            },
            {
                "title": "Review apartment lease renewal terms",
                "priority": "urgent",
                "status": "todo",
                "category": "Personal",
                "tags": ["finance", "home"],
                "due_date": tomorrow,
            },
            {
                "title": "Read two chapters of Designing Data-Intensive Apps",
                "priority": "low",
                "status": "todo",
                "category": "Study",
                "tags": ["reading"],
                "due_date": next_week,
            },
            {
                "title": "Organize desk cables and camera bag",
                "priority": "low",
                "status": "todo",
                "category": "Personal",
                "tags": ["home"],
            },
        ]
        created = [self.create_task(item) for item in samples]
        return created

    def export_data(self) -> dict[str, Any]:
        return {
            "exported_at": _now_iso(),
            "categories": self.list_categories(),
            "tasks": self.list_tasks(status="all"),
        }

    def import_data(self, payload: dict[str, Any]) -> dict[str, int]:
        imported_categories = 0
        imported_tasks = 0

        for cat in payload.get("categories", []):
            name = str(cat.get("name", "")).strip()
            color = str(cat.get("color", "#D94E2A")).strip() or "#D94E2A"
            if name:
                try:
                    self.create_category(name, color)
                    imported_categories += 1
                except ValueError:
                    pass

        for task in payload.get("tasks", []):
            if str(task.get("title", "")).strip():
                self.create_task(task)
                imported_tasks += 1

        return {
            "categories": imported_categories,
            "tasks": imported_tasks,
        }
