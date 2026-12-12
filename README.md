# Python To-Do List (TaskFlow)

A full-featured, zero-dependency Python web application for managing tasks, backed by SQLite and a modern responsive browser UI.

## Features

- **Full Task Management**: Create, edit, complete, and delete tasks with detailed notes and subtasks/checklists.
- **Due Dates & Overdue Detection**: Set due dates and times with automatic *Due Today* and *Overdue* indicators.
- **Priorities**: Four levels (`low`, `medium`, `high`, `urgent`) with visual color accents and priority sorting.
- **Categories & Tags**: Custom color-coded categories plus multi-tag filtering (`#python`, `#work`, etc.).
- **Search, Filter & Sort**: Instant search across titles, notes, categories, and tags; filter by status, priority, category, or tag; sort by smart order, due date, priority, newest, or title.
- **Recurring Tasks**: Daily, weekly, and monthly recurrence—completing a recurring task automatically schedules its next occurrence (with fresh subtasks).
- **Reminders & Alerts**: Per-task reminder timestamps with live in-app banners, audio chime, browser notifications, 10-minute snooze, and dismiss actions.
- **Dashboard & Extras**: Completion progress tracker, Dark/Light theme toggle, keyboard shortcuts (`N` for new task, `/` to search), and JSON export/import backup.

## Quick Start

Requires **Python 3.10+** (no third-party packages needed).

```bash
git clone https://github.com/<your-username>/python-todo-list.git
cd python-todo-list
python3 app.py
```

The app starts at `http://127.0.0.1:8000` and opens automatically in your browser.

### CLI Options

```bash
python3 app.py --host 0.0.0.0 --port 8080 --db data/my_tasks.db --no-browser
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## Project Structure

```text
python-todo-list/
├── app.py                  # CLI entry point
├── todo_app/
│   ├── database.py         # SQLite storage, recurrence logic, stats & backup
│   ├── server.py           # ThreadingHTTPServer & JSON REST API
│   └── static/
│       ├── index.html      # Responsive SPA UI
│       ├── styles.css      # Dark/Light theme styling
│       └── app.js          # Frontend logic & reminder polling
└── tests/
    └── test_todo_app.py    # Unit and HTTP API integration tests
```
