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

    def test_delete_sprint_cascades(self):
        task = self.add_task()
        self.assertEqual(self.client.delete(f"/api/sprints/{self.sprint_id}").status_code, 204)
        self.assertEqual(self.client.get(f"/api/tasks/{task['id']}/history").status_code, 404)


if __name__ == "__main__":
    unittest.main()
