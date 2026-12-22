import os
import sqlite3
from datetime import datetime, timedelta, timezone

from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB = os.path.join(BASE_DIR, "redline.db")
TS_FORMAT = "%Y-%m-%d %H:%M:%S"
STATUSES = ("todo", "in_progress", "submitted", "changes_requested", "approved")

# Who may move a deliverable from one status to another. The first move listed is the main one.
MOVES = {
    "student": {
        "todo": ["in_progress"],
        "in_progress": ["submitted"],
        "submitted": ["in_progress"],                       # take back
        "changes_requested": ["submitted", "in_progress"],
    },
    "prof": {
        "submitted": ["approved", "changes_requested"],
        "approved": ["changes_requested"],                  # undo
    },
}


class InvalidMove(Exception):
    pass


def now_ts():
    """Current UTC time in the same format SQLite's datetime() produces."""
    return datetime.now(timezone.utc).strftime(TS_FORMAT)


def today():
    return datetime.now(timezone.utc).date()


def week_start(day):
    """The Monday of the week that contains day."""
    return day - timedelta(days=day.weekday())


def connect(path=None):
    conn = sqlite3.connect(path or os.environ.get("REDLINE_DB", DEFAULT_DB))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn):
    with open(os.path.join(BASE_DIR, "schema.sql"), encoding="utf-8") as f:
        conn.executescript(f.read())
    conn.commit()


def add_user(conn, name, email, password, role):
    return conn.execute(
        "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)",
        (name, email, generate_password_hash(password), role),
    ).lastrowid


def add_project(conn, title, goal, start, end, student_id, prof_id, at=None):
    return conn.execute(
        "INSERT INTO projects (title, goal, start_date, end_date, student_id, prof_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (title, goal, start, end, student_id, prof_id, at or now_ts()),
    ).lastrowid


def add_deliverable(conn, project_id, title, weight=1, at=None):
    """Insert a deliverable and its first status_history row. Returns the new id."""
    new_id = conn.execute(
        "INSERT INTO deliverables (project_id, title, weight) VALUES (?, ?, ?)",
        (project_id, title, weight),
    ).lastrowid
    conn.execute("INSERT INTO status_history (deliverable_id, status, changed_at) VALUES (?, 'todo', ?)",
                 (new_id, at or now_ts()))
    return new_id


def allowed_moves(role, status):
    return MOVES[role].get(status, [])


def move_deliverable(conn, deliverable_id, status, role, report_url=None, at=None):
    """Move a deliverable and record it. Raises InvalidMove if this role can't make this move."""
    current = conn.execute("SELECT status FROM deliverables WHERE id = ?", (deliverable_id,)).fetchone()["status"]
    if status not in allowed_moves(role, current):
        raise InvalidMove(f"can't move from {current} to {status}")
    if status == "submitted" and not report_url:
        raise ValueError("report_url is required")
    # Matching on the old status means two people moving it at once can't both succeed.
    changed = conn.execute(
        "UPDATE deliverables SET status = ?, report_url = COALESCE(?, report_url) WHERE id = ? AND status = ?",
        (status, report_url, deliverable_id, current),
    ).rowcount
    if not changed:
        raise InvalidMove("someone else just moved this")
    conn.execute("INSERT INTO status_history (deliverable_id, status, changed_at) VALUES (?, ?, ?)",
                 (deliverable_id, status, at or now_ts()))


def save_update(conn, project_id, week, done, next=None, blockers=None, at=None):
    """Create or replace a week's update. An edited update counts as unread again."""
    conn.execute(
        """INSERT INTO weekly_updates (project_id, week_start, done, next, blockers, submitted_at)
           VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT (project_id, week_start) DO UPDATE SET
               done = excluded.done, next = excluded.next, blockers = excluded.blockers,
               submitted_at = excluded.submitted_at, read_at = NULL""",
        (project_id, week, done, next or None, blockers or None, at or now_ts()),
    )
    return conn.execute("SELECT id FROM weekly_updates WHERE project_id = ? AND week_start = ?",
                        (project_id, week)).fetchone()["id"]
