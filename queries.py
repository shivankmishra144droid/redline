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
