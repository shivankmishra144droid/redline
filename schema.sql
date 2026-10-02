-- All timestamps are UTC text in 'YYYY-MM-DD HH:MM:SS' (SQLite's datetime() format),
-- so string comparisons against datetime('now', ...) are correct.

CREATE TABLE IF NOT EXISTS sprints (
    id         INTEGER PRIMARY KEY,
    name       TEXT    NOT NULL,
    goal       TEXT,
    start_date TEXT    NOT NULL,              -- 'YYYY-MM-DD'
    end_date   TEXT    NOT NULL,              -- 'YYYY-MM-DD', inclusive
    CHECK (end_date >= start_date)
);

CREATE TABLE IF NOT EXISTS tasks (
    id         INTEGER PRIMARY KEY,
    sprint_id  INTEGER NOT NULL REFERENCES sprints(id) ON DELETE CASCADE,
    title      TEXT    NOT NULL,
    points     INTEGER NOT NULL DEFAULT 1 CHECK (points >= 0),
    status     TEXT    NOT NULL DEFAULT 'todo' CHECK (status IN ('todo', 'doing', 'done')),
    assignee   TEXT,
    created_at TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- One row per status a task enters, including its initial status.
-- The burndown, cycle time and "stuck" reports are all derived from this table.
CREATE TABLE IF NOT EXISTS status_history (
    id         INTEGER PRIMARY KEY,
    task_id    INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    status     TEXT    NOT NULL CHECK (status IN ('todo', 'doing', 'done')),
    changed_at TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_tasks_sprint   ON tasks(sprint_id);
CREATE INDEX IF NOT EXISTS idx_history_task   ON status_history(task_id, changed_at);
