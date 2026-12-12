"""HTTP server and JSON REST API for the To-Do List web application."""

from __future__ import annotations

import json
import mimetypes
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .database import TodoDatabase

STATIC_DIR = Path(__file__).parent / "static"


class TodoHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer carrying a shared TodoDatabase instance."""

    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        db: TodoDatabase,
    ) -> None:
        self.db = db
        super().__init__(server_address, TodoRequestHandler)


class TodoRequestHandler(BaseHTTPRequestHandler):
    """Handles static UI assets and JSON REST API requests."""

    server: TodoHTTPServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        # Keep console output concise unless debugging.
        return

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, message: str, status: int) -> None:
        self._send_json({"error": message}, status=status)

    def _read_json_body(self) -> dict[str, Any]:
        length_header = self.headers.get("Content-Length")
        if not length_header:
            return {}
        try:
            length = int(length_header)
        except ValueError as exc:
            raise ValueError("Invalid Content-Length header.") from exc
        raw = self.rfile.read(length)
        if not raw:
            return {}
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError("Invalid JSON request body.") from exc
        if not isinstance(parsed, dict):
            raise ValueError("JSON request body must be an object.")
        return parsed

    def _serve_static(self, rel_path: str) -> None:
        clean_path = "index.html" if rel_path in ("", "/") else rel_path.lstrip("/")
        target = (STATIC_DIR / clean_path).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            self._send_error_json("Not found", HTTPStatus.NOT_FOUND)
            return

        content_type, _ = mimetypes.guess_type(str(target))
        content = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type or "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    # ── HTTP Verbs ──────────────────────────────────────────────────────────

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if not path.startswith("/api/"):
            self._serve_static(path)
            return

        db = self.server.db

        if path == "/api/tasks":
            tasks = db.list_tasks(
                status=query.get("status", ["all"])[0],
                priority=query.get("priority", [None])[0],
                category=query.get("category", [None])[0],
                tag=query.get("tag", [None])[0],
                search=query.get("search", [None])[0],
                sort=query.get("sort", ["smart"])[0],
            )
            self._send_json({"tasks": tasks})
            return

        match = re.fullmatch(r"/api/tasks/(\d+)", path)
        if match:
            task = db.get_task(int(match.group(1)))
            if not task:
                self._send_error_json("Task not found", HTTPStatus.NOT_FOUND)
                return
            self._send_json(task)
            return

        if path == "/api/categories":
            self._send_json({"categories": db.list_categories()})
            return

        if path == "/api/stats":
            self._send_json(db.get_stats())
            return

        if path == "/api/reminders/due":
            self._send_json({"reminders": db.due_reminders()})
            return

        if path == "/api/export":
            self._send_json(db.export_data())
            return

        self._send_error_json("Endpoint not found", HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        db = self.server.db

        try:
            body = self._read_json_body()
        except ValueError as exc:
            self._send_error_json(str(exc), HTTPStatus.BAD_REQUEST)
            return

        try:
            if path == "/api/tasks":
                task = db.create_task(body)
                self._send_json(task, status=HTTPStatus.CREATED)
                return

            match = re.fullmatch(r"/api/tasks/(\d+)/toggle", path)
            if match:
                result = db.toggle_task(int(match.group(1)))
                if not result:
                    self._send_error_json("Task not found", HTTPStatus.NOT_FOUND)
                    return
                self._send_json(result)
                return

            match = re.fullmatch(r"/api/tasks/(\d+)/subtasks", path)
            if match:
                subtask = db.add_subtask(int(match.group(1)), str(body.get("title", "")))
                if not subtask:
                    self._send_error_json("Task not found", HTTPStatus.NOT_FOUND)
                    return
                self._send_json(subtask, status=HTTPStatus.CREATED)
                return

            match = re.fullmatch(r"/api/subtasks/(\d+)/toggle", path)
            if match:
                subtask = db.toggle_subtask(int(match.group(1)))
                if not subtask:
                    self._send_error_json("Subtask not found", HTTPStatus.NOT_FOUND)
                    return
                self._send_json(subtask)
                return

            match = re.fullmatch(r"/api/tasks/(\d+)/reminder/snooze", path)
            if match:
                minutes = int(body.get("minutes", 10))
                task = db.snooze_reminder(int(match.group(1)), minutes=minutes)
                if not task:
                    self._send_error_json("Task not found", HTTPStatus.NOT_FOUND)
                    return
                self._send_json(task)
                return

            match = re.fullmatch(r"/api/tasks/(\d+)/reminder/dismiss", path)
            if match:
                task = db.dismiss_reminder(int(match.group(1)))
                if not task:
                    self._send_error_json("Task not found", HTTPStatus.NOT_FOUND)
                    return
                self._send_json(task)
                return

            if path == "/api/tasks/clear-completed":
                removed = db.clear_completed()
                self._send_json({"deleted": removed})
                return

            if path == "/api/categories":
                cat = db.create_category(
                    str(body.get("name", "")),
                    str(body.get("color", "#6366f1")),
                )
                self._send_json(cat, status=HTTPStatus.CREATED)
                return

            if path == "/api/import":
                summary = db.import_data(body)
                self._send_json({"imported": summary})
                return

        except ValueError as exc:
            self._send_error_json(str(exc), HTTPStatus.BAD_REQUEST)
            return

        self._send_error_json("Endpoint not found", HTTPStatus.NOT_FOUND)

    def do_PUT(self) -> None:  # noqa: N802
        self._handle_update()

    def do_PATCH(self) -> None:  # noqa: N802
        self._handle_update()

    def _handle_update(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        db = self.server.db

        match = re.fullmatch(r"/api/tasks/(\d+)", path)
        if not match:
            self._send_error_json("Endpoint not found", HTTPStatus.NOT_FOUND)
            return

        try:
            body = self._read_json_body()
            updated = db.update_task(int(match.group(1)), body)
        except ValueError as exc:
            self._send_error_json(str(exc), HTTPStatus.BAD_REQUEST)
            return

        if not updated:
            self._send_error_json("Task not found", HTTPStatus.NOT_FOUND)
            return

        self._send_json(updated)

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        db = self.server.db

        match = re.fullmatch(r"/api/tasks/(\d+)", path)
        if match:
            deleted = db.delete_task(int(match.group(1)))
            if not deleted:
                self._send_error_json("Task not found", HTTPStatus.NOT_FOUND)
                return
            self._send_json({"deleted": True})
            return

        match = re.fullmatch(r"/api/subtasks/(\d+)", path)
        if match:
            deleted = db.delete_subtask(int(match.group(1)))
            if not deleted:
                self._send_error_json("Subtask not found", HTTPStatus.NOT_FOUND)
                return
            self._send_json({"deleted": True})
            return

        match = re.fullmatch(r"/api/categories/(\d+)", path)
        if match:
            try:
                deleted = db.delete_category(int(match.group(1)))
            except ValueError as exc:
                self._send_error_json(str(exc), HTTPStatus.BAD_REQUEST)
                return
            if not deleted:
                self._send_error_json("Category not found", HTTPStatus.NOT_FOUND)
                return
            self._send_json({"deleted": True})
            return

        self._send_error_json("Endpoint not found", HTTPStatus.NOT_FOUND)


def create_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    db_path: str | Path = "data/todo.db",
) -> TodoHTTPServer:
    """Create a configured TodoHTTPServer instance."""
    db = TodoDatabase(db_path=db_path)
    return TodoHTTPServer((host, port), db=db)
