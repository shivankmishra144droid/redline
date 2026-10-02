"""SQL used by the burndown chart and the /reports page.

Kept as plain strings so the reports page can show the exact SQL it ran.
"""
from datetime import datetime, timezone

# Remaining points at the end of each sprint day, rebuilt from status_history:
# a task counts on day D if it existed by then, and counts as remaining if its
# latest status by end of D is not 'done'. LEFT JOIN keeps days for empty sprints.
BURNDOWN_SQL = """
WITH RECURSIVE days(d) AS (
    SELECT date(:start)
    UNION ALL
    SELECT date(d, '+1 day') FROM days WHERE d < date(:end)
),
state AS (
    SELECT days.d, t.points,
           (SELECT h.status
              FROM status_history h
             WHERE h.task_id = t.id
               AND h.changed_at < datetime(days.d, '+1 day')
             ORDER BY h.changed_at DESC, h.id DESC
             LIMIT 1) AS status
      FROM days
      LEFT JOIN tasks t ON t.sprint_id = :sprint_id
)
SELECT d AS day,
       COALESCE(SUM(CASE WHEN status IS NOT NULL AND status <> 'done' THEN points END), 0) AS remaining,
       COALESCE(SUM(CASE WHEN status IS NOT NULL THEN points END), 0) AS scope
  FROM state
 GROUP BY d
 ORDER BY d
"""


def burndown(conn, sprint, today=None):
    """Return labels, actual remaining (None for future days), ideal line and scope."""
    today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    rows = conn.execute(BURNDOWN_SQL, {
        "start": sprint["start_date"], "end": sprint["end_date"], "sprint_id": sprint["id"],
    }).fetchall()
    labels = [r["day"] for r in rows]
    remaining = [r["remaining"] if r["day"] <= today else None for r in rows]
    scope = [r["scope"] for r in rows]
    # Ideal line starts from what was committed on day one; fall back to the
    # largest scope if the sprint was planned late.
    start_scope = scope[0] if scope and scope[0] else max(scope, default=0)
    n = len(rows)
    ideal = [round(start_scope * (1 - i / (n - 1)), 2) if n > 1 else 0 for i in range(n)]
    return {"labels": labels, "remaining": remaining, "ideal": ideal, "scope": scope}


# ---- /reports ------------------------------------------------------------

# Velocity counts a task as completed if its latest status by the end of the
# sprint's last day was 'done' - work finished after the sprint doesn't count.
VELOCITY_SQL = """
SELECT s.name       AS sprint,
       s.start_date,
       s.end_date,
       COALESCE(SUM(t.points), 0) AS committed,
       COALESCE(SUM(CASE WHEN (SELECT h.status
                                 FROM status_history h
                                WHERE h.task_id = t.id
                                  AND h.changed_at < datetime(s.end_date, '+1 day')
                                ORDER BY h.changed_at DESC, h.id DESC
                                LIMIT 1) = 'done'
                         THEN t.points END), 0) AS completed
  FROM sprints s
  LEFT JOIN tasks t ON t.sprint_id = s.id
 GROUP BY s.id
 ORDER BY s.start_date
"""

STUCK_SQL = """
SELECT t.id,
       t.title,
       COALESCE(t.assignee, '(unassigned)')                 AS assignee,
       t.points,
       s.name                                               AS sprint,
       h.changed_at                                         AS in_doing_since,
       ROUND(julianday('now') - julianday(h.changed_at), 1) AS days_in_doing
  FROM tasks t
  JOIN sprints s        ON s.id = t.sprint_id
  JOIN status_history h ON h.id = (SELECT id
                                     FROM status_history
                                    WHERE task_id = t.id
                                    ORDER BY changed_at DESC, id DESC
                                    LIMIT 1)
 WHERE t.status = 'doing'
   AND h.changed_at <= datetime('now', '-3 days')
 ORDER BY days_in_doing DESC
"""

ASSIGNEE_SQL = """
SELECT COALESCE(assignee, '(unassigned)')                    AS assignee,
       COUNT(*)                                              AS tasks,
       SUM(points)                                           AS points,
       SUM(CASE WHEN status = 'done'  THEN points ELSE 0 END) AS done_points,
       SUM(CASE WHEN status = 'doing' THEN 1      ELSE 0 END) AS in_progress
  FROM tasks
 GROUP BY 1
 ORDER BY done_points DESC, assignee
"""

CYCLE_TIME_SQL = """
WITH spans AS (
    SELECT t.sprint_id,
           MIN(CASE WHEN h.status = 'doing' THEN h.changed_at END) AS started,
           MAX(CASE WHEN h.status = 'done'  THEN h.changed_at END) AS finished
      FROM tasks t
      JOIN status_history h ON h.task_id = t.id
     WHERE t.status = 'done'
     GROUP BY t.id
)
SELECT s.name                                                  AS sprint,
       COUNT(*)                                                AS done_tasks,
       ROUND(AVG(julianday(finished) - julianday(started)), 1) AS avg_cycle_days,
       ROUND(MAX(julianday(finished) - julianday(started)), 1) AS max_cycle_days
  FROM spans
  JOIN sprints s ON s.id = spans.sprint_id
 WHERE started IS NOT NULL
 GROUP BY s.id
 ORDER BY s.start_date
"""

REPORTS = [
    {"key": "velocity", "title": "Velocity per sprint",
     "description": "Points committed vs. points done by the last day of each sprint.",
     "sql": VELOCITY_SQL},
    {"key": "stuck", "title": "Tasks stuck in \"doing\" for more than 3 days",
     "description": "Uses the time each task last changed status, not when it was created.",
     "sql": STUCK_SQL},
    {"key": "assignees", "title": "Points by assignee",
     "description": "Workload and throughput per person across all sprints.",
     "sql": ASSIGNEE_SQL},
    {"key": "cycle_time", "title": "Cycle time per sprint",
     "description": "Days from a task first entering \"doing\" to it reaching \"done\".",
     "sql": CYCLE_TIME_SQL},
]


def run_report(conn, report):
    cur = conn.execute(report["sql"])
    columns = [c[0] for c in cur.description]
    return {**report, "sql": report["sql"].strip(), "columns": columns,
            "rows": [dict(r) for r in cur.fetchall()]}
