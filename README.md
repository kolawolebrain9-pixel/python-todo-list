# Paperline — Smart To-Do List & Day Planner

A calm, editorial-grade task manager built with **FastAPI**, **Pydantic v2**, **SQLite**, and a bespoke **Warm Editorial Paper** web interface.

## What Makes It Effortless

- **Natural-Language Quick Capture**: Type `"Pay rent tomorrow 5pm !high #finance every month"` and Paperline parses the due date, time, priority (`!urgent`/`!high`/`!medium`/`!low` or `p1`–`p4`), `#tags`, `@Category`, and recurrence live as you type.
- **Calm Views Built Around Your Day**:
  - **Today**: Due today + overdue tasks, with a live daily Focus Ring.
  - **Inbox**: Unscheduled tasks waiting for a date.
  - **Upcoming**: Grouped into *Overdue*, *Today*, *Tomorrow*, *This Week*, and *Later*.
  - **Board (Kanban)**: Drag and drop cards across *To Do*, *In Progress*, and *Done*.
  - **All Tasks** & **Logbook** (completed archive).
- **Slide-Over Detail Inspector**: Click any task to edit title, notes, checklist subtasks, due-date presets, reminders, recurrence, and tags inline with auto-save.
- **Command Palette (`Ctrl+K` / `⌘K`) & Undo Toasts**: Jump anywhere by keyboard, and undo accidental deletes or completions with one click.
- **Warm Editorial Paper & Warm Espresso Themes**: High-craft light and dark themes with zero browser popup dialogs.
- **Full REST API + Swagger Docs**: Auto-generated OpenAPI docs at `/docs`.

## Quick Start

```bash
git clone https://github.com/kolawolebrain9-pixel/python-todo-list.git
cd python-todo-list
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

Opens at `http://127.0.0.1:8000` (API docs at `http://127.0.0.1:8000/docs`).

## Running Tests

```bash
.venv/bin/pytest -v
```
