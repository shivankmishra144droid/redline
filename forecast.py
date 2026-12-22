"""When will a project finish? A Monte Carlo simulation of its remaining work.

Take the number of deliverables approved in each past week, then replay the future many
times by drawing random past weeks until nothing is left. The share of replays that end
in time is the chance of finishing by the deadline.
"""
import random
from collections import Counter
from datetime import date, timedelta

import db

RUNS = 10_000
MAX_WEEKS = 52
MIN_WEEKS = 4       # full weeks of history needed before a forecast means anything
MIN_APPROVED = 3

# How many approvals fell in each full week. Only deliverables that are still approved
# count, at their latest approval.
HISTORY_SQL = """
SELECT date(MAX(h.changed_at), 'weekday 0', '-6 days') AS week
  FROM deliverables d
  JOIN status_history h ON h.deliverable_id = d.id AND h.status = 'approved'
 WHERE d.project_id = ? AND d.status = 'approved'
 GROUP BY d.id
"""


def simulate(history, remaining, runs=RUNS, seed=0):
    """Weeks needed in each run. Runs that pass MAX_WEEKS count as MAX_WEEKS + 1."""
    rng = random.Random(seed)
    results = []
    for _ in range(runs):
        left, weeks = remaining, 0
        while left > 0 and weeks <= MAX_WEEKS:
            left -= rng.choice(history)
            weeks += 1
        results.append(weeks)
    return results


def percentile(sorted_values, p):
    return sorted_values[min(len(sorted_values) - 1, int(p * len(sorted_values)))]


def chance_label(chance):
    """Rounded to 5%, and never 0% or 100%: a simulation can't be that sure."""
    if chance < 0.05:
        return "under 5%"
    if chance > 0.95:
        return "over 95%"
    return f"{round(chance * 20) * 5}%"


def for_project(conn, project, today=None):
    today = today or db.today()
    counts = Counter(r["status"] == "approved" for r in conn.execute(
        "SELECT status FROM deliverables WHERE project_id = ?", (project["id"],)))
    remaining = counts[False]
    if not remaining:
        return {"status": "complete" if counts[True] else "no_deliverables"}
    end = date.fromisoformat(project["end_date"])
    if end < today:
        return {"status": "overdue"}

    first = db.week_start(date.fromisoformat(project["start_date"]) + timedelta(days=6))
    approved = Counter(r["week"] for r in conn.execute(HISTORY_SQL, (project["id"],)))
    full_weeks = max(0, (db.week_start(today) - first).days // 7)
    history = [approved[(first + timedelta(weeks=i)).isoformat()] for i in range(full_weeks)]
    if full_weeks < MIN_WEEKS or sum(history) < MIN_APPROVED:
        return {"status": "not_enough_history"}

    # Seeded by project and day, so refreshing the page doesn't change the answer.
    runs = sorted(simulate(history, remaining, seed=f"{project['id']}-{today}"))
    ends = lambda weeks: today + timedelta(weeks=weeks)
    in_time = [w for w in runs if ends(w) <= end]
    share = Counter(runs)
    last = min(percentile(runs, 0.97), 20)
    return {
        "status": "ready",
        "chance": chance_label(len(in_time) / len(runs)),
        "p50": ends(percentile(runs, 0.50)).isoformat(),
        "p85": ends(percentile(runs, 0.85)).isoformat(),
        "weeks": [{"ends": ends(w).isoformat(), "share": round(share[w] / len(runs), 4), "late": ends(w) > end}
                  for w in range(1, last + 1)],
    }
