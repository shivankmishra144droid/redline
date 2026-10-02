import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402


class ApiTest(unittest.TestCase):
    def setUp(self):
        fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.client = create_app(self.db_path).test_client()
        r = self.client.post("/api/sprints", json={
            "name": "Sprint 1", "start_date": "2026-09-01", "end_date": "2026-09-14"})
        self.assertEqual(r.status_code, 201)
        self.sprint_id = r.get_json()["id"]

    def tearDown(self):
        os.remove(self.db_path)

    def add_task(self, **kw):
        payload = {"title": "Task", "points": 3, **kw}
        r = self.client.post(f"/api/sprints/{self.sprint_id}/tasks", json=payload)
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()

    def test_create_and_move_task_records_history(self):
        task = self.add_task(assignee="Asha")
        self.assertEqual(task["status"], "todo")
        self.client.post(f"/api/tasks/{task['id']}/move", json={"status": "doing"})
        r = self.client.post(f"/api/tasks/{task['id']}/move", json={"status": "done"})
        self.assertEqual(r.get_json()["status"], "done")
        history = self.client.get(f"/api/tasks/{task['id']}/history").get_json()
        self.assertEqual([h["status"] for h in history], ["todo", "doing", "done"])

    def test_sprint_progress(self):
        self.add_task(points=5)
        done = self.add_task(points=3)
        self.client.post(f"/api/tasks/{done['id']}/move", json={"status": "done"})
        sprint = self.client.get(f"/api/sprints/{self.sprint_id}").get_json()
        self.assertEqual((sprint["committed"], sprint["done"]), (8, 3))

    def test_validation(self):
        r = self.client.post(f"/api/sprints/{self.sprint_id}/tasks", json={"title": ""})
        self.assertEqual(r.status_code, 400)
        task = self.add_task()
        r = self.client.post(f"/api/tasks/{task['id']}/move", json={"status": "blocked"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.post("/api/tasks/999/move", json={"status": "done"}).status_code, 404)
        r = self.client.post("/api/sprints", json={
            "name": "Bad", "start_date": "2026-09-10", "end_date": "2026-09-01"})
        self.assertEqual(r.status_code, 400)

    def test_burndown_from_history(self):
        import db
        import queries
        conn = db.connect(self.db_path)
        a = db.add_task(conn, self.sprint_id, "a", 5, at="2026-09-01 09:00:00")
        db.add_task(conn, self.sprint_id, "b", 3, at="2026-09-01 09:00:00")
        db.add_task(conn, self.sprint_id, "scope creep", 2, at="2026-09-03 12:00:00")
        db.move_task(conn, a, "done", at="2026-09-02 15:00:00")
        conn.commit()
        sprint = {"id": self.sprint_id, "start_date": "2026-09-01", "end_date": "2026-09-14"}
        data = queries.burndown(conn, sprint, today="2026-09-04")
        conn.close()
        self.assertEqual(len(data["labels"]), 14)
        self.assertEqual(data["remaining"][:4], [8, 3, 5, 5])
        self.assertIsNone(data["remaining"][4])
        self.assertEqual((data["ideal"][0], data["ideal"][-1]), (8, 0))

    def test_reports(self):
        import db
        conn = db.connect(self.db_path)
        stuck = db.add_task(conn, self.sprint_id, "stuck", 5, assignee="Asha", at="2026-09-01 09:00:00")
        db.move_task(conn, stuck, "doing", at="2026-09-02 09:00:00")
        fresh = db.add_task(conn, self.sprint_id, "fresh", 2)
        db.move_task(conn, fresh, "doing")
        done = db.add_task(conn, self.sprint_id, "done", 3, at="2026-09-01 09:00:00")
        db.move_task(conn, done, "doing", at="2026-09-02 09:00:00")
        db.move_task(conn, done, "done", at="2026-09-04 09:00:00")
        conn.commit()
        conn.close()
        r = self.client.get("/api/reports/stuck").get_json()
        self.assertEqual([row["title"] for row in r["rows"]], ["stuck"])
        v = self.client.get("/api/reports/velocity").get_json()["rows"][0]
        self.assertEqual((v["committed"], v["completed"]), (10, 3))
        c = self.client.get("/api/reports/cycle_time").get_json()["rows"][0]
        self.assertEqual(c["avg_cycle_days"], 2.0)
        page = self.client.get("/reports")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"velocity-chart", page.data)

    def test_delete_sprint_cascades(self):
        task = self.add_task()
        self.assertEqual(self.client.delete(f"/api/sprints/{self.sprint_id}").status_code, 204)
        self.assertEqual(self.client.get(f"/api/tasks/{task['id']}/history").status_code, 404)


if __name__ == "__main__":
    unittest.main()
