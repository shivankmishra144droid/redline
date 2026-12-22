import os
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import date
from unittest.mock import patch

from werkzeug.security import generate_password_hash

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db  # noqa: E402
import forecast  # noqa: E402
import queries  # noqa: E402
import seed  # noqa: E402
from app import create_app  # noqa: E402

TODAY = date(2026, 12, 22)          # a Tuesday
THIS_WEEK, LAST_WEEK = "2026-12-21", "2026-12-14"
LINK = "https://docs.example.com/report"


class Base(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.addCleanup(os.remove, self.path)
        # Hashing is slow on purpose; tests don't need it.
        for p in (patch("db.today", return_value=TODAY), patch("db.generate_password_hash", lambda pw: f"plain${pw}")):
            p.start()
            self.addCleanup(p.stop)
        self.app = create_app(self.path)
        self.conn = db.connect(self.path)
        self.addCleanup(self.conn.close)
        self.prof, self.other_prof = self.user("prof", "Prof"), self.user("prof", "Other prof")
        self.student, self.other = self.user("student", "Student"), self.user("student", "Other")
        self.project = self.make_project(self.student)

    def user(self, role, name):
        return db.add_user(self.conn, name, f"{name.replace(' ', '')}@x.test".lower(), "pw", role)

    def make_project(self, student, start="2026-11-02", end="2027-02-21", prof=None, at=None):
        new = db.add_project(self.conn, "P", "", start, end, student, prof or self.prof, at or f"{start} 09:00:00")
        self.conn.commit()
        return new

    def deliverable(self, project=None, *moves, weight=1, title="D", at="2026-11-02 09:00:00"):
        """moves: (status, timestamp) pairs."""
        new = db.add_deliverable(self.conn, project or self.project, title, weight, at)
        for status, when in moves:
            role = "prof" if status in ("approved", "changes_requested") else "student"
            db.move_deliverable(self.conn, new, status, role, LINK if status == "submitted" else None, when)
        self.conn.commit()
        return new

    def client(self, user):
        client = self.app.test_client()
        if user:
            with client.session_transaction() as s:
                s["user_id"] = user
        return client

    def call(self, user, method, path, body=None):
        return self.client(user).open(path, method=method, json={} if body is None and method != "GET" else body)


class AccessTest(Base):
    def test_every_route_needs_login(self):
        for rule in self.app.url_map.iter_rules():
            if rule.endpoint in ("login", "healthz", "static"):
                continue
            path = rule.rule.replace("<week>", THIS_WEEK)
            for arg in rule.arguments:
                path = path.replace(f"<int:{arg}>", "1")
            for method in rule.methods - {"HEAD", "OPTIONS"}:
                r = self.call(None, method, path)
                self.assertIn(r.status_code, (401, 302), f"{method} {path}")
                if r.status_code == 302:
                    self.assertEqual(r.location, "/login")

    def test_only_the_student_and_their_prof_can_see_a_project(self):
        d = self.deliverable()
        u = db.save_update(self.conn, self.project, THIS_WEEK, "x")
        self.conn.commit()
        p = f"/api/projects/{self.project}"
        routes = [("GET", p), ("GET", f"/projects/{self.project}"), ("POST", f"{p}/deliverables"),
                  ("PUT", f"{p}/updates/{THIS_WEEK}"), ("POST", f"/api/deliverables/{d}/move"),
                  ("DELETE", f"/api/deliverables/{d}"), ("POST", f"/api/deliverables/{d}/comments"),
                  ("POST", f"/api/updates/{u}/read"), ("POST", f"/api/updates/{u}/comments")]
        for method, path in routes:
            for outsider in (self.other, self.other_prof):
                self.assertEqual(self.call(outsider, method, path).status_code, 404, f"{method} {path}")
            for insider in (self.student, self.prof):
                if method != "DELETE":
                    self.assertNotEqual(self.call(insider, method, path).status_code, 404, f"{method} {path}")

    def test_prof_only_pages(self):
        self.assertEqual(self.call(self.student, "GET", "/reports").status_code, 403)
        self.assertEqual(self.call(self.student, "POST", "/api/projects").status_code, 403)

    def test_login(self):
        with patch("db.generate_password_hash", generate_password_hash):
            db.add_user(self.conn, "Real", "real@x.test", "right", "student")
        self.conn.commit()
        c = self.app.test_client()
        wrong = c.post("/login", data={"email": "real@x.test", "password": "no"})
        unknown = c.post("/login", data={"email": "nobody@x.test", "password": "no"})
        self.assertEqual((wrong.status_code, unknown.status_code), (401, 401))
        self.assertIn(b"Email or password is wrong.", wrong.data)
        self.assertIn(b"Email or password is wrong.", unknown.data)
        self.assertEqual(c.post("/login", data={"email": "REAL@x.test", "password": "right"}).location, "/")
        c.post("/logout")
        self.assertEqual(c.get("/").location, "/login")

    def test_other_sites_cannot_post(self):
        r = self.client(self.student).post(f"/api/projects/{self.project}/deliverables", data={"title": "x"})
        self.assertEqual(r.status_code, 400)


class ReviewTest(Base):
    def move(self, user, d, status, **extra):
        return self.call(user, "POST", f"/api/deliverables/{d}/move", {"status": status, **extra}).status_code

    def test_full_review(self):
        d = self.deliverable()
        self.assertEqual(self.move(self.student, d, "in_progress"), 200)
        self.assertEqual(self.move(self.student, d, "submitted", report_url=LINK), 200)
        self.assertEqual(self.move(self.prof, d, "changes_requested"), 200)
        self.assertEqual(self.move(self.student, d, "submitted", report_url=LINK + "2"), 200)
        self.assertEqual(self.move(self.prof, d, "approved"), 200)
        self.assertEqual(self.move(self.prof, d, "approved"), 409)
        history = [r["status"] for r in self.conn.execute(
            "SELECT status FROM status_history WHERE deliverable_id = ? ORDER BY id", (d,))]
        self.assertEqual(history, ["todo", "in_progress", "submitted", "changes_requested", "submitted", "approved"])
        self.assertEqual(self.conn.execute("SELECT report_url FROM deliverables").fetchone()[0], LINK + "2")

    def test_every_move(self):
        for role in ("student", "prof"):
            for before in db.STATUSES:
                for after in db.STATUSES:
                    d = self.deliverable()
                    self.conn.execute("UPDATE deliverables SET status = ? WHERE id = ?", (before, d))
                    if after in db.MOVES[role].get(before, []):
                        db.move_deliverable(self.conn, d, after, role, LINK)
                    else:
                        with self.assertRaises(db.InvalidMove):
                            db.move_deliverable(self.conn, d, after, role, LINK)

    def test_student_cannot_approve(self):
        d = self.deliverable(None, ("in_progress", None), ("submitted", None))
        self.assertEqual(self.move(self.student, d, "approved"), 403)
        self.assertEqual(self.conn.execute("SELECT status FROM deliverables").fetchone()[0], "submitted")

    def test_report_link_must_be_a_web_address(self):
        d = self.deliverable(None, ("in_progress", None))
        for bad in ("javascript:alert(1)", "data:text/html,x", "notaurl", "", "https://", "http://[bad"):
            self.assertEqual(self.move(self.student, d, "submitted", report_url=bad), 400, bad)

    def test_student_can_only_delete_unstarted_work(self):
        started, fresh = self.deliverable(None, ("in_progress", None)), self.deliverable()
        self.assertEqual(self.call(self.student, "DELETE", f"/api/deliverables/{started}").status_code, 403)
        self.assertEqual(self.call(self.student, "DELETE", f"/api/deliverables/{fresh}").status_code, 204)
        self.assertEqual(self.call(self.prof, "DELETE", f"/api/deliverables/{started}").status_code, 204)

    def test_bad_input_is_400(self):
        path = f"/api/projects/{self.project}/deliverables"
        for body in ({}, {"title": " "}, {"title": 5}, [], {"title": "x", "weight": 0},
                     {"title": "x", "weight": "3"}, {"title": "x", "weight": True}):
            self.assertEqual(self.call(self.student, "POST", path, body).status_code, 400, body)

    def test_new_project_creates_the_student_once(self):
        body = {"title": "T", "start_date": "2026-12-01", "end_date": "2027-03-01",
                "student_name": "New", "student_email": "new@x.test"}
        first = self.call(self.prof, "POST", "/api/projects", body)
        self.assertEqual(first.status_code, 201)
        self.assertTrue(first.get_json()["password"])
        self.assertIsNone(self.call(self.prof, "POST", "/api/projects", body).get_json()["password"])
        for bad in ({"end_date": "2026-01-01"}, {"start_date": "soon"}, {"student_email": "otherprof@x.test"}):
            self.assertEqual(self.call(self.prof, "POST", "/api/projects", {**body, **bad}).status_code, 400, bad)


class UpdateTest(Base):
    def put(self, week=THIS_WEEK, user=None, **body):
        return self.call(user or self.student, "PUT", f"/api/projects/{self.project}/updates/{week}",
                         {"done": "Did things", **body}).status_code

    def test_editing_marks_it_unread_again(self):
        self.assertEqual(self.put(), 200)
        self.conn.execute("UPDATE weekly_updates SET read_at = 'x'")
        self.conn.commit()
        self.assertEqual(self.put(done="More", blockers=" "), 200)
        rows = self.conn.execute("SELECT done, blockers, read_at FROM weekly_updates").fetchall()
        self.assertEqual([tuple(r) for r in rows], [("More", None, None)])

    def test_only_this_week_and_only_the_student(self):
        self.assertEqual(self.put(LAST_WEEK), 409)
        self.assertEqual(self.put("2026-12-28"), 409)
        self.assertEqual(self.put(user=self.prof), 403)
        self.assertEqual(self.put(done=" "), 400)
        self.conn.execute("UPDATE projects SET end_date = '2026-12-20'")
        self.conn.commit()
        self.assertEqual(self.put(), 409)

    def test_reading_an_edited_update_is_refused(self):
        u = db.save_update(self.conn, self.project, THIS_WEEK, "v2", at="2026-12-22 10:00:00")
        self.conn.commit()
        read = lambda user, at: self.call(user, "POST", f"/api/updates/{u}/read", {"submitted_at": at}).status_code
        self.assertEqual(read(self.prof, "2026-12-22 09:00:00"), 409)
        self.assertEqual(read(self.student, "2026-12-22 10:00:00"), 403)
        self.assertEqual(read(self.prof, "2026-12-22 10:00:00"), 200)

    def test_weekly_log_shows_gaps(self):
        self.conn.execute("UPDATE projects SET start_date = '2026-12-02', created_at = '2026-12-02 09:00:00'")
        db.save_update(self.conn, self.project, LAST_WEEK, "x")
        self.conn.commit()
        data = self.call(self.student, "GET", f"/api/projects/{self.project}").get_json()
        # The first, partial week isn't counted as missed.
        self.assertEqual([(w["week_start"], bool(w["update"])) for w in data["weeks"]],
                         [(LAST_WEEK, True), ("2026-12-07", False)])
        self.assertTrue(data["can_report"])


class HomeTest(Base):
    def test_groups(self):
        self.conn.execute("DELETE FROM projects")
        expected = {}

        def case(name, group, missed, updates=(), status=None, **project):
            p = self.make_project(self.user("student", name), **project)
            path = {"submitted": ["in_progress", "submitted"], "todo": [],
                    "approved": ["in_progress", "submitted", "approved"]}
            if status:
                self.deliverable(p, *[(s, "2026-12-18 09:00:00") for s in path[status]])
            for week, blocker, read in updates:
                u = db.save_update(self.conn, p, week, "x", None, blocker)
                if read:
                    self.conn.execute("UPDATE weekly_updates SET read_at = 'x' WHERE id = ?", (u,))
            expected[name] = (group, missed)

        case("blocker beats waiting", "stuck", 0, [(THIS_WEEK, "no data", False)], "submitted")
        case("waiting", "waiting", 0, [(THIS_WEEK, None, False)], "submitted")
        case("overdue", "overdue", 13, [], "todo", start="2026-09-07", end="2026-12-06")
        case("never reported", "missed", 7)
        case("missed two", "missed", 2, [("2026-11-30", None, True)], "todo")
        case("unread", "unread", 0, [(THIS_WEEK, None, False)], "todo")
        case("missed one", "not_reported", 1, [("2026-12-07", None, True)], "todo")
        case("started mid-week", "not_reported", 0, [], "todo", start="2026-12-15")
        case("added late", "not_reported", 0, [], "todo", at="2026-12-16 09:00:00")
        case("blocker was read", "up_to_date", 0, [(THIS_WEEK, "no data", True)], "todo")
        case("not started", "up_to_date", 0, [], "todo", start="2027-01-04")
        case("finished", "complete", 2, [("2026-11-30", None, True)], "approved")
        self.make_project(self.other, prof=self.other_prof)
        self.conn.commit()
        rows = queries.home(self.conn, self.prof, TODAY)
        self.assertEqual({r["student"]: (r["attention"], r["missed"]) for r in rows}, expected)

    def test_pages_render(self):
        self.conn.execute("UPDATE users SET name = '<b>x</b>' WHERE id = ?", (self.student,))
        self.conn.commit()
        page = self.call(self.prof, "GET", "/")
        self.assertIn(b"&lt;b&gt;x&lt;/b&gt;", page.data)
        self.assertIn(b"0 of 1 reported", page.data)
        self.assertEqual(self.call(self.student, "GET", "/").location, f"/projects/{self.project}")
        self.assertIn(b"set up your project yet", self.call(self.other, "GET", "/").data)
        self.assertEqual(self.call(self.prof, "GET", "/reports").status_code, 200)


class NumbersTest(Base):
    def burndown(self, start, end, today=TODAY):
        project = {"id": self.project, "start_date": start, "end_date": end}
        return queries.burndown(self.conn, project, today)

    def test_burndown(self):
        self.deliverable(None, ("in_progress", "2026-11-03 09:00:00"), ("submitted", "2026-11-10 09:00:00"),
                         ("approved", "2026-11-18 09:00:00"), weight=5)
        self.deliverable(weight=3)
        self.deliverable(weight=2, at="2026-11-17 09:00:00")
        weeks = self.burndown("2026-11-02", "2027-02-21")
        self.assertEqual(len(weeks), 16)
        # Submitted work still counts as left; later additions raise the total.
        self.assertEqual([w["remaining"] for w in weeks[:3]], [8, 8, 5])
        self.assertEqual([w["remaining"] for w in weeks[7:9]], [5, None])
        self.assertEqual([i for i, w in enumerate(weeks) if w["current"]], [7])
        self.assertEqual((weeks[0]["ideal"], weeks[-1]["ideal"]), (8, 0))

    def test_burndown_odd_lengths(self):
        weeks = self.burndown("2026-09-01", "2026-09-17")   # Tuesday to Thursday
        self.assertEqual([(w["first_day"], w["last_day"]) for w in weeks],
                         [("2026-09-01", "2026-09-06"), ("2026-09-07", "2026-09-13"), ("2026-09-14", "2026-09-17")])
        self.assertEqual(len(self.burndown("2026-12-22", "2026-12-22")), 1)

    def test_feedback_leaves_out_submissions_taken_back(self):
        self.deliverable(None, ("in_progress", "2026-11-01 09:00:00"),
                         ("submitted", "2026-11-02 09:00:00"), ("changes_requested", "2026-11-04 09:00:00"),
                         ("submitted", "2026-11-07 09:00:00"), ("approved", "2026-11-11 09:00:00"))
        self.deliverable(None, ("in_progress", "2026-11-01 09:00:00"),
                         ("submitted", "2026-11-02 09:00:00"), ("in_progress", "2026-11-30 09:00:00"))
        row = queries.run_report(self.conn, "feedback", self.prof)["rows"][0]
        self.assertEqual((row["reviews"], row["avg_days"], row["longest_days"]), (2, 3.0, 4.0))
        self.assertEqual(queries.run_report(self.conn, "feedback", self.other_prof)["rows"], [])

    def test_usual_times(self):
        for days in range(1, 11):
            self.deliverable(None, ("in_progress", "2026-11-03 09:00:00"), ("submitted", f"2026-11-{3 + days:02} 09:00:00"))
        row = queries.run_report(self.conn, "usual", self.prof)["rows"][0]
        self.assertEqual((row["status"], row["stays"], row["p50_days"], row["p85_days"]), ("in_progress", 10, 5.0, 9.0))
        self.assertEqual(queries.slow_limits(self.conn, self.prof), {"in_progress": 9.0})

    def test_too_few_stays_flags_nothing(self):
        self.deliverable(None, ("in_progress", "2026-11-01 09:00:00"), ("submitted", "2026-11-02 09:00:00"))
        self.assertEqual(queries.slow_limits(self.conn, self.prof), {})


class ForecastTest(Base):
    def test_simulation_matches_known_answers(self):
        self.assertEqual(set(forecast.simulate([1, 1, 1], 3)), {3})
        runs = forecast.simulate([0, 1], 1)
        self.assertAlmostEqual(sum(w <= 2 for w in runs) / len(runs), 0.75, delta=0.02)
        runs = forecast.simulate([0, 1], 3)
        self.assertAlmostEqual(sum(w <= 5 for w in runs) / len(runs), 0.5, delta=0.02)
        self.assertEqual(set(forecast.simulate([0], 1, runs=10)), {forecast.MAX_WEEKS + 1})

    def test_never_claims_certainty(self):
        self.assertEqual([forecast.chance_label(c) for c in (0, 0.04, 0.5, 0.86, 0.96, 1)],
                         ["under 5%", "under 5%", "50%", "85%", "over 95%", "over 95%"])

    def forecast(self, **project):
        row = dict(self.conn.execute("SELECT * FROM projects WHERE id = ?", (self.project,)).fetchone())
        return forecast.for_project(self.conn, {**row, **project}, TODAY)

    def approve(self, *days):
        for day in days:
            self.deliverable(None, ("in_progress", f"{day} 08:00:00"), ("submitted", f"{day} 09:00:00"),
                             ("approved", f"{day} 10:00:00"))

    def test_states(self):
        self.assertEqual(self.forecast()["status"], "no_deliverables")
        self.approve("2026-11-10", "2026-11-20")
        self.assertEqual(self.forecast()["status"], "complete")
        self.deliverable()
        self.assertEqual(self.forecast()["status"], "not_enough_history")
        self.approve("2026-12-01")
        ready = self.forecast()
        self.assertEqual(ready["status"], "ready")
        self.assertEqual(ready, self.forecast())            # the same all day
        self.assertEqual(self.forecast(end_date="2026-12-20")["status"], "overdue")
        self.assertEqual(self.forecast(start_date="2026-12-07")["status"], "not_enough_history")

    def test_deadline_changes_the_chance(self):
        self.approve("2026-11-10", "2026-11-20", "2026-12-01")
        self.deliverable()
        self.assertEqual(self.forecast(end_date="2026-12-25")["chance"], "under 5%")
        self.assertEqual(self.forecast(end_date="2027-11-01")["chance"], "over 95%")


class SeedTest(unittest.TestCase):
    def test_demo_covers_every_group_on_any_weekday(self):
        fast = patch("db.generate_password_hash", lambda pw: "x")
        with fast, tempfile.TemporaryDirectory() as folder, patch("builtins.print"):
            for day in range(21, 28):
                today, path = date(2026, 12, day), os.path.join(folder, f"{day}.db")
                with patch("db.today", return_value=today), patch("db.now_ts", return_value=f"{today} 00:05:00"):
                    seed.main(path)
                with closing(db.connect(path)) as conn:
                    rows = queries.home(conn, 1, today)
                    self.assertEqual({r["attention"] for r in rows}, {k for k, _ in queries.GROUPS}, today)
                    kinds = {forecast.for_project(conn, r, today)["status"] for r in rows}
                    self.assertLessEqual({"ready", "not_enough_history", "complete", "overdue"}, kinds)
                    late = conn.execute("SELECT COUNT(*) FROM status_history WHERE changed_at > ?", (f"{today} 00:05:00",))
                    self.assertEqual(late.fetchone()[0], 0)
                    backwards = conn.execute("""SELECT COUNT(*) FROM status_history a JOIN status_history b
                        ON a.deliverable_id = b.deliverable_id AND a.id < b.id AND a.changed_at > b.changed_at""")
                    self.assertEqual(backwards.fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
