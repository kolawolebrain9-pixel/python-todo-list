#!/usr/bin/env python3
"""Entry point for running the Python To-Do List web application."""

from __future__ import annotations

import argparse
import threading
import webbrowser
from pathlib import Path

from todo_app.server import create_server


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the Python To-Do List web application."
    )
    parser.add_argument("--host", default="127.0.0.1", help="Host interface to bind.")
    parser.add_argument("--port", type=int, default=8000, help="Port number to serve on.")
    parser.add_argument(
        "--db",
        default="data/todo.db",
        help="Path to the SQLite database file (default: data/todo.db).",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the app in a web browser.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    server = create_server(host=args.host, port=args.port, db_path=Path(args.db))
    url = f"http://{args.host}:{args.port}"
    print(f"To-Do List running at {url} (database: {args.db})")
    print("Press Ctrl+C to stop.")

    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
