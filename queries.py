"""SQL behind the prof's home page, the burndown and the /reports page.

Report queries are plain strings so the page can show the exact SQL it ran.
"""
import db

# One row per project, whatever state it is in, sorted by how much it needs the prof.
# `missed` counts the full weeks in a row, up to last week, without an update. It starts
# from the project's first full week and stops at its last one.
HOME_SQL = """
WITH work AS (
    SELECT project_id,
           COUNT(*)                                        AS deliverables,
           SUM(status = 'approved')                        AS approved,
           SUM(weight)                                     AS weight,
           SUM(CASE WHEN status = 'approved' THEN weight ELSE 0 END) AS approved_weight,
           MIN(CASE WHEN status = 'submitted' THEN
               (SELECT MAX(h.changed_at) FROM status_history h WHERE h.deliverable_id = d.id)
           END)                                            AS oldest_submitted
      FROM deliverables d
     GROUP BY project_id
), reports AS (
    SELECT project_id,
           MAX(week_start)                                 AS last_week,
           MIN(CASE WHEN read_at IS NULL THEN submitted_at END) AS oldest_unread,
           MAX(CASE WHEN read_at IS NULL THEN blockers END)     AS blocker
      FROM weekly_updates
     GROUP BY project_id
), due AS (
    SELECT p.*,
           date(max(start_date, date(created_at)), '+6 days', 'weekday 0', '-6 days') AS first_due,
           min(date(:monday, '-7 days'), date(end_date, 'weekday 0', '-6 days'))      AS last_due
      FROM projects p
     WHERE p.prof_id = :prof
), facts AS (
    SELECT due.id, due.title, u.name AS student, due.start_date, due.end_date,
           COALESCE(deliverables, 0) AS deliverables, COALESCE(approved, 0) AS approved,
           COALESCE(weight, 0) AS weight, COALESCE(approved_weight, 0) AS approved_weight,
           COALESCE(deliverables > 0 AND approved = deliverables, 0) AS finished,
           oldest_submitted, oldest_unread, blocker, last_week,
           COALESCE(last_week = :monday, 0) AS reported,
           max(0, CAST(julianday(last_due) - julianday(
               max(COALESCE(last_week, ''), date(first_due, '-7 days'))) AS INTEGER) / 7) AS missed
      FROM due
      JOIN users u        ON u.id = due.student_id
      LEFT JOIN work      ON work.project_id = due.id
      LEFT JOIN reports r ON r.project_id = due.id
)
SELECT *,
       CASE WHEN blocker IS NOT NULL                            THEN 'stuck'
            WHEN oldest_submitted IS NOT NULL                   THEN 'waiting'
            WHEN NOT finished AND end_date < :today             THEN 'overdue'
            WHEN NOT finished AND missed >= 2                   THEN 'missed'
            WHEN oldest_unread IS NOT NULL                      THEN 'unread'
            WHEN finished                                       THEN 'complete'
            WHEN NOT reported AND start_date <= :today          THEN 'not_reported'
            ELSE 'up_to_date' END AS attention
  FROM facts
 ORDER BY missed DESC, COALESCE(oldest_submitted, oldest_unread), id
"""

GROUPS = [
    ("stuck", "Stuck"),
    ("waiting", "Waiting for your approval"),
    ("overdue", "Overdue"),
    ("missed", "Missed 2 or more updates"),
    ("unread", "New updates to read"),
    ("not_reported", "No update yet this week"),
    ("up_to_date", "Up to date"),
    ("complete", "Complete"),
]


def home(conn, prof_id, today=None):
    today = today or db.today()
    params = {"prof": prof_id, "today": today.isoformat(), "monday": db.week_start(today).isoformat()}
    return [dict(r) for r in conn.execute(HOME_SQL, params)]


# Weight left at the end of each week, rebuilt from status_history: a deliverable counts in
# a week if it existed by then, and counts as left until its latest status is 'approved'.
BURNDOWN_SQL = """
WITH RECURSIVE weeks(monday) AS (
    SELECT date(:start, 'weekday 0', '-6 days')
    UNION ALL
    SELECT date(monday, '+7 days') FROM weeks WHERE date(monday, '+7 days') <= :end
), state AS (
    SELECT monday, d.weight,
           (SELECT h.status
              FROM status_history h
             WHERE h.deliverable_id = d.id
               AND h.changed_at < datetime(monday, '+7 days')
             ORDER BY h.changed_at DESC, h.id DESC
             LIMIT 1) AS status
      FROM weeks
      LEFT JOIN deliverables d ON d.project_id = :project
)
SELECT monday,
       max(monday, :start)              AS first_day,
       min(date(monday, '+6 days'), :end) AS last_day,
       COALESCE(SUM(CASE WHEN status <> 'approved' THEN weight END), 0) AS remaining,
       COALESCE(SUM(CASE WHEN status IS NOT NULL THEN weight END), 0)   AS scope
  FROM state
 GROUP BY monday
 ORDER BY monday
"""


def burndown(conn, project, today=None):
    """One entry per week. Weeks that haven't started have remaining = None."""
    today = today or db.today()
    rows = conn.execute(BURNDOWN_SQL, {
        "start": project["start_date"], "end": project["end_date"], "project": project["id"]}).fetchall()
    this_week = db.week_start(today).isoformat()
    # The ideal line starts from the first plan, or the biggest one if planning came later.
    scope = rows[0]["scope"] or max(r["scope"] for r in rows)
    n = len(rows)
    return [{"first_day": r["first_day"], "last_day": r["last_day"], "scope": r["scope"],
             "current": r["monday"] == this_week,
             "remaining": r["remaining"] if r["monday"] <= this_week else None,
             "ideal": round(scope * (1 - i / (n - 1)), 2) if n > 1 else 0}
            for i, r in enumerate(rows)]


# ---- /reports ------------------------------------------------------------

PROGRESS_SQL = """
SELECT u.name AS student,
       COALESCE(SUM(CASE WHEN d.status = 'approved' THEN d.weight END), 0) AS approved_weight,
       COALESCE(SUM(d.weight), 0)                                          AS total_weight,
       ROUND(100.0 * SUM(CASE WHEN d.status = 'approved' THEN d.weight ELSE 0 END)
             / SUM(d.weight))                                              AS percent
  FROM projects p
  JOIN users u             ON u.id = p.student_id
  LEFT JOIN deliverables d ON d.project_id = p.id
 WHERE p.prof_id = :prof
 GROUP BY p.id
 ORDER BY percent DESC, student
"""

# LEAD pairs each submission with whatever happened next. Submissions the student took
# back were never reviewed, so they are left out.
FEEDBACK_SQL = """
WITH steps AS (
    SELECT p.id AS project_id, u.name AS student, h.status, h.changed_at,
           LEAD(h.status)     OVER w AS next_status,
           LEAD(h.changed_at) OVER w AS next_at
      FROM status_history h
      JOIN deliverables d ON d.id = h.deliverable_id
      JOIN projects p     ON p.id = d.project_id
      JOIN users u        ON u.id = p.student_id
     WHERE p.prof_id = :prof
    WINDOW w AS (PARTITION BY h.deliverable_id ORDER BY h.changed_at, h.id)
)
SELECT student,
       COUNT(*)                                                    AS reviews,
       ROUND(AVG(julianday(next_at) - julianday(changed_at)), 1)   AS avg_days,
       ROUND(MAX(julianday(next_at) - julianday(changed_at)), 1)   AS longest_days
  FROM steps
 WHERE status = 'submitted' AND next_status IN ('approved', 'changes_requested')
 GROUP BY project_id
 ORDER BY avg_days DESC
"""

# Every finished stay in a status, ranked by length. p50 is the typical stay; only
# about 1 in 7 lasts longer than p85.
USUAL_SQL = """
WITH stays AS (
    SELECT h.status,
           julianday(LEAD(h.changed_at) OVER (PARTITION BY h.deliverable_id ORDER BY h.changed_at, h.id))
             - julianday(h.changed_at) AS days
      FROM status_history h
      JOIN deliverables d ON d.id = h.deliverable_id
      JOIN projects p     ON p.id = d.project_id
     WHERE p.prof_id = :prof
), ranked AS (
    SELECT status, days,
           ROW_NUMBER() OVER (PARTITION BY status ORDER BY days) AS position,
           COUNT(*)     OVER (PARTITION BY status)               AS stays
      FROM stays
     WHERE days IS NOT NULL AND status IN ('in_progress', 'submitted', 'changes_requested')
)
SELECT status, stays,
       ROUND(MIN(CASE WHEN position >= 0.50 * stays THEN days END), 1) AS p50_days,
       ROUND(MIN(CASE WHEN position >= 0.85 * stays THEN days END), 1) AS p85_days
  FROM ranked
 GROUP BY status
 ORDER BY status = 'changes_requested', status
"""

REPORTS = {"progress": PROGRESS_SQL, "feedback": FEEDBACK_SQL, "usual": USUAL_SQL}
ENOUGH_STAYS = 10


def run_report(conn, key, prof_id):
    return {"key": key, "sql": REPORTS[key].strip(),
            "rows": [dict(r) for r in conn.execute(REPORTS[key], {"prof": prof_id})]}


def slow_limits(conn, prof_id):
    """Days in each status after which a deliverable is taking longer than usual."""
    return {r["status"]: r["p85_days"] for r in conn.execute(USUAL_SQL, {"prof": prof_id})
            if r["stays"] >= ENOUGH_STAYS}
