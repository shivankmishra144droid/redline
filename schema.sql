-- All timestamps are UTC text in 'YYYY-MM-DD HH:MM:SS' (SQLite's datetime() format)
-- and all dates are 'YYYY-MM-DD', so string comparisons are correct.
-- A week runs Monday to Sunday and is named by its Monday.

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    name          TEXT    NOT NULL,
    email         TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT    NOT NULL,
    role          TEXT    NOT NULL CHECK (role IN ('student', 'prof'))
);

CREATE TABLE IF NOT EXISTS projects (
    id         INTEGER PRIMARY KEY,
    title      TEXT    NOT NULL,
    goal       TEXT,
    start_date TEXT    NOT NULL,
    end_date   TEXT    NOT NULL,              -- inclusive
    student_id INTEGER NOT NULL REFERENCES users(id),
    prof_id    INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT    NOT NULL DEFAULT (datetime('now')),
    CHECK (end_date >= start_date)
);

CREATE TABLE IF NOT EXISTS deliverables (
    id         INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title      TEXT    NOT NULL,
    weight     INTEGER NOT NULL DEFAULT 1 CHECK (weight >= 1),
    status     TEXT    NOT NULL DEFAULT 'todo'
               CHECK (status IN ('todo', 'in_progress', 'submitted', 'changes_requested', 'approved')),
    report_url TEXT                           -- the latest link the student submitted
);

-- One row per status a deliverable enters, including its first one.
-- The burndown, forecast and waiting-time reports are all derived from this table.
CREATE TABLE IF NOT EXISTS status_history (
    id             INTEGER PRIMARY KEY,
    deliverable_id INTEGER NOT NULL REFERENCES deliverables(id) ON DELETE CASCADE,
    status         TEXT    NOT NULL,
    changed_at     TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS weekly_updates (
    id           INTEGER PRIMARY KEY,
    project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    week_start   TEXT    NOT NULL CHECK (strftime('%w', week_start) = '1'),
    done         TEXT    NOT NULL,
    next         TEXT,
    blockers     TEXT,
    submitted_at TEXT    NOT NULL DEFAULT (datetime('now')),
    read_at      TEXT,                        -- NULL until the prof marks it read
    UNIQUE (project_id, week_start)
);

-- A comment belongs to a deliverable or to a weekly update, never both.
CREATE TABLE IF NOT EXISTS comments (
    id             INTEGER PRIMARY KEY,
    deliverable_id INTEGER REFERENCES deliverables(id) ON DELETE CASCADE,
    update_id      INTEGER REFERENCES weekly_updates(id) ON DELETE CASCADE,
    author_id      INTEGER NOT NULL REFERENCES users(id),
    body           TEXT    NOT NULL,
    created_at     TEXT    NOT NULL DEFAULT (datetime('now')),
    CHECK ((deliverable_id IS NULL) <> (update_id IS NULL))
);

CREATE INDEX IF NOT EXISTS idx_projects_prof    ON projects(prof_id);
CREATE INDEX IF NOT EXISTS idx_projects_student ON projects(student_id);
CREATE INDEX IF NOT EXISTS idx_deliverables     ON deliverables(project_id);
CREATE INDEX IF NOT EXISTS idx_history          ON status_history(deliverable_id, changed_at);
