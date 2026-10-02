import os
import sqlite3
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB = os.path.join(BASE_DIR, "sprints.db")
TS_FORMAT = "%Y-%m-%d %H:%M:%S"
STATUSES = ("todo", "doing", "done")


def now_ts():
    """Current UTC time in the same format SQLite's datetime() produces."""
    return datetime.now(timezone.utc).strftime(TS_FORMAT)


def connect(path=None):
    conn = sqlite3.connect(path or os.environ.get("SPRINT_DB", DEFAULT_DB))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn):
    with open(os.path.join(BASE_DIR, "schema.sql"), encoding="utf-8") as f:
        conn.executescript(f.read())
    conn.commit()


def add_task(conn, sprint_id, title, points=1, assignee=None, status="todo", at=None):
    """Insert a task and its initial status_history row. Returns the new task id."""
    at = at or now_ts()
    cur = conn.execute(
        "INSERT INTO tasks (sprint_id, title, points, status, assignee, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (sprint_id, title, points, status, assignee, at),
    )
    conn.execute(
        "INSERT INTO status_history (task_id, status, changed_at) VALUES (?, ?, ?)",
        (cur.lastrowid, status, at),
    )
    return cur.lastrowid


def move_task(conn, task_id, status, at=None):
    """Change a task's status and record it. Returns False if the task doesn't exist."""
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    row = conn.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        return False
    if row["status"] == status:
        return True
    at = at or now_ts()
    conn.execute("UPDATE tasks SET status = ? WHERE id = ?", (status, task_id))
    conn.execute(
        "INSERT INTO status_history (task_id, status, changed_at) VALUES (?, ?, ?)",
        (task_id, status, at),
    )
    return True
