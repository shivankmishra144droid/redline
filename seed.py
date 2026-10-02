"""Seed the database with three finished sprints and one in progress.

Dates are relative to today, so the board, burndown and "stuck" report always
look live. Deterministic (fixed RNG seed).

    python seed.py            # wipe sprints.db and reseed
    SPRINT_DB=demo.db python seed.py
"""
import os
import random
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone

import db

TEAM = ["Asha", "Ben", "Chen", "Dana", "Eli"]
SPRINT_DAYS = 14

PAST_SPRINTS = [
    ("Sprint 1 · Checkout MVP", "Customers can pay for a cart end to end", [
        ("Cart page layout", 3), ("Cart API: add/remove items", 5), ("Price calculation service", 5),
        ("Stripe test-mode integration", 8), ("Order confirmation email", 3), ("Order table migration", 2),
        ("Empty-cart state", 1), ("Checkout form validation", 3), ("Smoke tests for checkout", 3),
    ]),
    ("Sprint 2 · Accounts", "Returning customers can log in and see orders", [
        ("Sign-up form", 3), ("Password reset flow", 5), ("Order history page", 5), ("Session handling", 3),
        ("Address book", 5), ("Rate-limit login endpoint", 2), ("Account settings page", 3),
        ("Fix: cart lost on login", 2), ("Accessibility pass on forms", 3),
    ]),
    ("Sprint 3 · Search & discovery", "Shoppers can find products in two clicks", [
        ("Search API with SQLite FTS", 8), ("Search results page", 5), ("Category filters", 5),
        ("Sort by price/popularity", 3), ("Search analytics events", 3), ("Typo tolerance spike", 2),
        ("Product card redesign", 3), ("Pagination", 2), ("Fix: filters reset on back", 2), ("Load test search", 3),
    ]),
]

# (title, points, assignee, final status, day moved to doing, day moved to done)
# Days are offsets from the sprint start; None means it never got there.
CURRENT_SPRINT = ("Sprint 4 · Build the sprint tracker", "Ship v0.1 of this tool and use it to run the sprint", [
    ("Write README with user stories", 1, "Asha", "done", 0, 0),
    ("Schema: sprints, tasks, status_history", 3, "Ben", "done", 0, 1),
    ("CRUD endpoints for sprints and tasks", 5, "Ben", "done", 1, 3),
    ("Board page with three columns", 5, "Chen", "done", 2, 4),
    ("Burndown chart from status history", 5, "Dana", "doing", 2, None),
    ("Reports page with SQL queries", 5, "Asha", "doing", 3, None),
    ("Drag and drop between columns", 2, "Chen", "doing", 6, None),
    ("Seed script with realistic data", 3, "Eli", "todo", None, None),
    ("Tag v0.1 and write retro", 1, "Asha", "todo", None, None),
    ("Dark mode", 2, "Chen", "todo", None, None),
])
SCOPE_CREEP = ("Fix: stuck report used created_at", 2, "Dana", "done", 4, 5, 4)  # + day added


def ts(day, hour, minute=0):
    return datetime.combine(day, time(hour, minute)).strftime(db.TS_FORMAT)


def add_sprint(conn, name, goal, start):
    end = start + timedelta(days=SPRINT_DAYS - 1)
    cur = conn.execute(
        "INSERT INTO sprints (name, goal, start_date, end_date) VALUES (?, ?, ?, ?)",
        (name, goal, start.isoformat(), end.isoformat()),
    )
    return cur.lastrowid


def seed_past_sprint(conn, rng, name, goal, tasks, start):
    sprint_id = add_sprint(conn, name, goal, start)
    planned = ts(start, 9, 30)
    for title, points in tasks:
        task_id = db.add_task(conn, sprint_id, title, points, rng.choice(TEAM), at=planned)
        began = rng.randint(0, 9)
        db.move_task(conn, task_id, "doing", at=ts(start + timedelta(days=began), rng.randint(9, 16)))
        if rng.random() < 0.15:
            # Didn't make it: returned to the backlog on the last day.
            db.move_task(conn, task_id, "todo", at=ts(start + timedelta(days=SPRINT_DAYS - 1), 17))
            continue
        finished = min(began + rng.randint(1, 4), SPRINT_DAYS - 1)
        db.move_task(conn, task_id, "done", at=ts(start + timedelta(days=finished), rng.randint(10, 18)))
    return sprint_id


def seed_current_sprint(conn, start, today):
    name, goal, tasks = CURRENT_SPRINT
    sprint_id = add_sprint(conn, name, goal, start)
    planned = ts(start, 9, 30)
    for title, points, who, _status, doing_day, done_day in tasks:
        task_id = db.add_task(conn, sprint_id, title, points, who, at=planned)
        if doing_day is not None:
            db.move_task(conn, task_id, "doing", at=ts(start + timedelta(days=doing_day), 11))
        if done_day is not None:
            db.move_task(conn, task_id, "done", at=ts(start + timedelta(days=done_day), 16))
    title, points, who, _status, doing_day, done_day, added_day = SCOPE_CREEP
    task_id = db.add_task(conn, sprint_id, title, points, who, at=ts(start + timedelta(days=added_day), 10))
    db.move_task(conn, task_id, "doing", at=ts(start + timedelta(days=doing_day), 10, 30))
    db.move_task(conn, task_id, "done", at=ts(start + timedelta(days=done_day), 15))
    assert start + timedelta(days=6) < today, "current sprint events must be in the past"
    return sprint_id


def main(path=None):
    path = path or os.environ.get("SPRINT_DB", db.DEFAULT_DB)
    if os.path.exists(path):
        os.remove(path)
    rng = random.Random(42)
    today = datetime.now(timezone.utc).date()
    current_start = today - timedelta(days=7)
    with closing(db.connect(path)) as conn:
        db.init_db(conn)
        for i, (name, goal, tasks) in enumerate(PAST_SPRINTS):
            start = current_start - timedelta(days=SPRINT_DAYS * (len(PAST_SPRINTS) - i))
            seed_past_sprint(conn, rng, name, goal, tasks, start)
        seed_current_sprint(conn, current_start, today)
        conn.commit()
        sprints, tasks, history = (conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                                   for t in ("sprints", "tasks", "status_history"))
    print(f"Seeded {path}: {sprints} sprints, {tasks} tasks, {history} status changes")


if __name__ == "__main__":
    main()
