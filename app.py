#!/usr/bin/env python3
"""CLI entry point for Paperline — Python To-Do List (FastAPI + Uvicorn)."""

from __future__ import annotations

import argparse
import os
import sys
import threading
import webbrowser
from pathlib import Path


def _ensure_venv() -> None:
    """Re-exec with local .venv Python if fastapi is not installed in the active interpreter."""
    try:
        import fastapi  # noqa: F401
        import uvicorn  # noqa: F401
        return
    except ImportError:
        venv_py = Path(__file__).resolve().parent / ".venv" / "bin" / "python"
        if venv_py.is_file() and Path(sys.executable).resolve() != venv_py.resolve():
            os.execv(str(venv_py), [str(venv_py), *sys.argv])
        print(
            "Missing dependencies. Run:\n"
            "  python3 -m venv .venv && .venv/bin/pip install -r requirements.txt",
            file=sys.stderr,
        )
        raise SystemExit(1)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Paperline To-Do List (FastAPI).")
    parser.add_argument("--host", default="127.0.0.1", help="Host interface to bind.")
    parser.add_argument("--port", type=int, default=8000, help="Port number.")
    parser.add_argument("--db", default="data/todo.db", help="SQLite database path.")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser.")
    return parser.parse_args()


def main() -> None:
    _ensure_venv()
    import uvicorn
    from todo_app.api import create_app

    args = parse_args()
    app = create_app(db_path=Path(args.db))
    url = f"http://{args.host}:{args.port}"
    print(f"Paperline To-Do List running at {url} (API docs: {url}/docs, db: {args.db})")
    print("Press Ctrl+C to stop.")

    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
