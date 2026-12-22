"""Fill the database with one prof and twelve students' projects.

Dates are relative to today, so every group on the prof's home page always has someone
in it. Everyone here is made up. Deterministic (fixed RNG seed).

    python seed.py            # wipe redline.db and reseed
    REDLINE_DB=demo.db python seed.py
"""
import os
import random
from contextlib import closing
from datetime import datetime, time, timedelta

import db

PASSWORD = "demo1234"
WEEKS = 16
PLAN = [("Project proposal", 1), ("Literature review", 2), ("Dataset ready", 3), ("Baseline working", 3),
        (None, 5), ("Evaluation", 3), ("Final report", 3)]   # None: the project's own main piece

# name, project, goal, main piece, weeks since start, deliverables approved,
# state of the next one (status, days in it), weeks missed just before this one,
# this week's update: None, "read", "unread" or the text of a blocker
STUDENTS = [
    ("Asha Rao", "Campus bus arrival predictor", "Tell students when the next shuttle really arrives",
     "Live prediction service", 8, 4, ("in_progress", 6), 0, "unread"),
    ("Ben Thomas", "Leaf disease detection", "Spot crop disease from a phone photo",
     "Mobile-sized model", 8, 3, ("submitted", 4), 0, "read"),
    ("Chitra Menon", "Kannada handwriting recognition", "Turn handwritten notes into searchable text",
     "Word-level recogniser", 8, 3, ("in_progress", 9), 0,
     "The GPU server has been down since Monday, so I can't train the larger model."),
    ("Dev Malhotra", "Pothole mapping from phone sensors", "Map bad roads using phones that are already in cars",
     "Detection pipeline", 8, 2, ("changes_requested", 17), 3, None),
    ("Esha Kulkarni", "Lecture notes search", "Find the right slide by describing it",
     "Semantic search index", 8, 4, ("submitted", 1), 0, "unread"),
    ("Farhan Ali", "Indoor air quality monitor", "Warn before a classroom gets stuffy",
     "Sensor network", 8, 3, ("in_progress", 5), 0, None),
    ("Gauri Joshi", "Library seat finder", "Show free seats without using cameras",
     "Occupancy model", 8, 4, ("in_progress", 3), 0, "read"),
    ("Harish Nair", "Hostel energy forecasting", "Predict tomorrow's electricity use",
     "Forecasting model", 8, 5, ("in_progress", 4), 0, "unread"),
    ("Ishita Sen", "Sign language alphabet tutor", "Practise fingerspelling with instant feedback",
     "Feedback interface", 18, 5, ("in_progress", 21), 5, None),
    ("Jatin Verma", "Music genre classifier", "Compare hand-made features with learned ones",
     "CNN on spectrograms", 12, 7, None, 0, None),
    ("Kavya Iyer", "Soil moisture network", "Water fields only when they need it",
     "Low-power radio link", 3, 1, ("in_progress", 6), 0, "read"),
    ("Manav Gill", "Exam timetable generator", "Build a timetable with no clashes",
     "Constraint solver", 8, 2, ("in_progress", 12), 1, None),
]

LOG = [
    ("Read four papers and wrote a one-page summary of each.", "Compare their evaluation methods."),
    ("Collected the first batch of data and wrote a script to clean it.", "Label a small sample by hand."),
    ("Labelled 300 samples. About 5% were unusable, so I dropped them.", "Split into training and test sets."),
    ("Got a simple baseline running end to end.", "Find out where it makes most of its mistakes."),
    ("Looked at the errors. Most come from one group of noisy inputs.", "Try filtering before training."),
    ("Filtering helped a little. Repeated each run five times to be sure.", "Start on the main piece."),
    ("Built the first version of the main piece. It works on the easy cases.", "Handle missing data."),
    ("Fixed the missing data problem and added tests for it.", "Measure speed as well as accuracy."),
    ("Rewrote the slow part. It is now about three times faster.", "Draft the method section."),
    ("Drafted the method section and made the first figures.", "Get feedback on the figures."),
    ("Reran everything on the full dataset. Results match the smaller test.", "Write up the results."),
    ("Showed it to three classmates and noted what confused them.", "Fix the two biggest problems."),
]
REVIEWS = ["Good start. Say why you chose this method over the others.",
           "The results need error bars. Please add them and resubmit.",
           "Clear and well organised. Approved."]


def main(path=None):
    path = path or os.environ.get("REDLINE_DB", db.DEFAULT_DB)
    if os.path.exists(path):
        os.remove(path)
    rng = random.Random(42)
    today, now = db.today(), db.now_ts()
    monday = db.week_start(today)

    def ts(day, hour):
        # Nothing in the demo may happen in the future.
        return min(datetime.combine(day, time(hour, rng.randint(0, 59))).strftime(db.TS_FORMAT), now)

    with closing(db.connect(path)) as conn:
        db.init_db(conn)
        prof = db.add_user(conn, "Dr. Meera Krishnan", "prof@demo.test", PASSWORD, "prof")
        for name, title, goal, main_piece, age, approved, current, missed, this_week in STUDENTS:
            student = db.add_user(conn, name, f"{name.split()[0].lower()}@demo.test", PASSWORD, "student")
            start = monday - timedelta(weeks=age)
            end = start + timedelta(weeks=WEEKS, days=-1)
            project = db.add_project(conn, title, goal, start.isoformat(), end.isoformat(), student, prof, ts(start, 7))
            url = f"https://example.com/{name.split()[0].lower()}/report"

            def comment(column, owner, author, body, at):
                conn.execute(f"INSERT INTO comments ({column}, author_id, body, created_at) VALUES (?, ?, ?, ?)",
                             (owner, author, body, at))

            # Approved deliverables are spread over the weeks up to the current one.
            busy = age * 7 - (current[1] + 8 if current else 10)
            reached = 0
            for i, (piece, weight) in enumerate(PLAN):
                item = db.add_deliverable(conn, project, piece or main_piece, weight, ts(start, 8))
                move = lambda status, role, day, link=None: db.move_deliverable(
                    conn, item, status, role, link, ts(day, rng.randint(9, 17)))
                if i < approved:
                    done = max(reached + 3, round(busy * (i + 1) / approved) + rng.randint(-2, 2))
                    span = done - reached
                    move("in_progress", "student", start + timedelta(days=reached))
                    if span >= 7 and rng.random() < 0.5:
                        move("submitted", "student", start + timedelta(days=done - 6), url)
                        day = start + timedelta(days=done - 4)
                        move("changes_requested", "prof", day)
                        comment("deliverable_id", item, prof, REVIEWS[rng.randint(0, 1)], ts(day, 18))
                        move("submitted", "student", start + timedelta(days=done - 2), url)
                    else:
                        move("submitted", "student", start + timedelta(days=done - rng.randint(1, min(span - 1, 5))), url)
                    move("approved", "prof", start + timedelta(days=done))
                    if rng.random() < 0.4:
                        comment("deliverable_id", item, prof, REVIEWS[2], ts(start + timedelta(days=done), 18))
                    reached = done
                elif i == approved and current:
                    status, days = current
                    since = today - timedelta(days=days)
                    path_to = {"in_progress": ["in_progress"], "submitted": ["in_progress", "submitted"],
                               "changes_requested": ["in_progress", "submitted", "changes_requested"]}[status]
                    for back, step in zip(range(len(path_to) - 1, -1, -1), path_to):
                        move(step, "prof" if step == "changes_requested" else "student",
                             since - timedelta(days=3 * back), url if step == "submitted" else None)
                    if status == "changes_requested":
                        comment("deliverable_id", item, prof, REVIEWS[1], ts(since, 18))

            weeks = min(age, WEEKS)
            for w in range(weeks - missed):
                week = start + timedelta(weeks=w)
                sent = week + timedelta(days=rng.randint(3, 5))
                done, next_ = LOG[w % len(LOG)]
                update = db.save_update(conn, project, week.isoformat(), done, next_, at=ts(sent, 17))
                conn.execute("UPDATE weekly_updates SET read_at = ? WHERE id = ?", (ts(sent, 21), update))
                if rng.random() < 0.25:
                    comment("update_id", update, prof, "Nice progress. Bring the numbers to our next meeting.", ts(sent, 21))
            if this_week:
                done, next_ = LOG[weeks % len(LOG)]
                blocker = this_week if this_week not in ("read", "unread") else None
                update = db.save_update(conn, project, monday.isoformat(), done, next_, blocker, ts(monday, 8))
                if this_week == "read":
                    conn.execute("UPDATE weekly_updates SET read_at = ? WHERE id = ?", (now, update))
        conn.commit()
    print(f"Seeded {path}: 1 prof, {len(STUDENTS)} students")


if __name__ == "__main__":
    main()
