"""FastAPI REST API and static frontend server for Paperline To-Do List."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .database import TodoDatabase
from .nlp import parse_quick_input
from .schemas import (
    CategoryCreate,
    QuickTaskCreate,
    ReorderRequest,
    SnoozeRequest,
    SubtaskCreate,
    TaskCreate,
    TaskUpdate,
)

STATIC_DIR = Path(__file__).parent / "static"


def create_app(db_path: str | Path = "data/todo.db") -> FastAPI:
    """Create and configure the Paperline FastAPI application."""
    app = FastAPI(
        title="Paperline — Smart To-Do List API",
        version="2.0.0",
        description="Warm editorial task manager with natural-language quick capture, Kanban board, subtasks, recurring tasks, and soft-delete Undo.",
    )
    db = TodoDatabase(db_path=db_path)
    app.state.db = db

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/parse")
    def preview_parse(q: str = Query(default="")) -> dict[str, Any]:
        if not q.strip():
            return {
                "title": "",
                "due_date": None,
                "priority": "medium",
                "category": "General",
                "tags": [],
                "recurrence": "none",
                "tokens": [],
            }
        return parse_quick_input(q)

    @app.get("/api/tasks")
    def list_tasks(
        status: str = Query(default="all"),
        priority: str | None = Query(default=None),
        category: str | None = Query(default=None),
        tag: str | None = Query(default=None),
        search: str | None = Query(default=None),
        sort: str = Query(default="manual"),
    ) -> dict[str, Any]:
        tasks = db.list_tasks(
            status=status,
            priority=priority,
            category=category,
            tag=tag,
            search=search,
            sort=sort,
        )
        return {"tasks": tasks}

    @app.post("/api/tasks/quick", status_code=201)
    def create_quick_task(payload: QuickTaskCreate) -> dict[str, Any]:
        parsed = parse_quick_input(payload.text)
        if parsed["category"] == "General" and payload.default_category:
            parsed["category"] = payload.default_category
        if parsed["due_date"] is None and payload.default_due_today:
            parsed["due_date"] = datetime.now().replace(
                hour=17, minute=0, second=0, microsecond=0
            ).strftime("%Y-%m-%dT%H:%M")
        try:
            task = db.create_task(parsed)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"task": task, "parsed": parsed}

    @app.post("/api/tasks", status_code=201)
    def create_task(payload: TaskCreate) -> dict[str, Any]:
        try:
            return db.create_task(payload.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/tasks/{task_id}")
    def get_task(task_id: int) -> dict[str, Any]:
        task = db.get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        return task

    @app.put("/api/tasks/{task_id}")
    @app.patch("/api/tasks/{task_id}")
    def update_task(task_id: int, payload: TaskUpdate) -> dict[str, Any]:
        patch = payload.model_dump(exclude_unset=True)
        try:
            updated = db.update_task(task_id, patch)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not updated:
            raise HTTPException(status_code=404, detail="Task not found")
        return updated

    @app.post("/api/tasks/{task_id}/toggle")
    def toggle_task(task_id: int) -> dict[str, Any]:
        res = db.toggle_task(task_id)
        if not res:
            raise HTTPException(status_code=404, detail="Task not found")
        return res

    @app.delete("/api/tasks/{task_id}")
    def delete_task(task_id: int) -> dict[str, Any]:
        if not db.soft_delete_task(task_id):
            raise HTTPException(status_code=404, detail="Task not found")
        return {"deleted": True, "id": task_id, "restorable": True}

    @app.post("/api/tasks/{task_id}/restore")
    def restore_task(task_id: int) -> dict[str, Any]:
        task = db.restore_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        return {"restored": True, "task": task}

    @app.post("/api/tasks/reorder")
    def reorder_tasks(payload: ReorderRequest) -> dict[str, int]:
        count = db.reorder_tasks([item.model_dump() for item in payload.items])
        return {"updated": count}

    @app.post("/api/tasks/clear-completed")
    def clear_completed() -> dict[str, int]:
        return {"deleted": db.clear_completed()}

    @app.post("/api/tasks/{task_id}/subtasks", status_code=201)
    def add_subtask(task_id: int, payload: SubtaskCreate) -> dict[str, Any]:
        try:
            sub = db.add_subtask(task_id, payload.title)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not sub:
            raise HTTPException(status_code=404, detail="Task not found")
        return sub

    @app.post("/api/subtasks/{subtask_id}/toggle")
    def toggle_subtask(subtask_id: int) -> dict[str, Any]:
        sub = db.toggle_subtask(subtask_id)
        if not sub:
            raise HTTPException(status_code=404, detail="Subtask not found")
        return sub

    @app.delete("/api/subtasks/{subtask_id}")
    def delete_subtask(subtask_id: int) -> dict[str, bool]:
        if not db.delete_subtask(subtask_id):
            raise HTTPException(status_code=404, detail="Subtask not found")
        return {"deleted": True}

    @app.get("/api/categories")
    def list_categories() -> dict[str, Any]:
        return {"categories": db.list_categories()}

    @app.post("/api/categories", status_code=201)
    def create_category(payload: CategoryCreate) -> dict[str, Any]:
        try:
            return db.create_category(payload.name, payload.color)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/categories/{category_id}")
    def delete_category(category_id: int) -> dict[str, bool]:
        try:
            deleted = db.delete_category(category_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not deleted:
            raise HTTPException(status_code=404, detail="Category not found")
        return {"deleted": True}

    @app.get("/api/stats")
    def stats() -> dict[str, Any]:
        return db.get_stats()

    @app.get("/api/reminders/due")
    def due_reminders() -> dict[str, Any]:
        return {"reminders": db.due_reminders()}

    @app.post("/api/tasks/{task_id}/reminder/snooze")
    def snooze_reminder(
        task_id: int, payload: SnoozeRequest = Body(default=SnoozeRequest())
    ) -> dict[str, Any]:
        task = db.snooze_reminder(task_id, minutes=payload.minutes)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        return task

    @app.post("/api/tasks/{task_id}/reminder/dismiss")
    def dismiss_reminder(task_id: int) -> dict[str, Any]:
        task = db.dismiss_reminder(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        return task

    @app.get("/api/export")
    def export_data() -> JSONResponse:
        return JSONResponse(
            content=db.export_data(),
            headers={"Content-Disposition": 'attachment; filename="paperline-backup.json"'},
        )

    @app.post("/api/import")
    def import_data(payload: dict[str, Any]) -> dict[str, Any]:
        return {"imported": db.import_data(payload)}

    @app.post("/api/demo-seed", status_code=201)
    def seed_demo() -> dict[str, Any]:
        tasks = db.seed_demo_tasks()
        return {"created": len(tasks), "tasks": tasks}

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/", StaticFiles(directory=str(STATIC_DIR)), name="static")
    return app
