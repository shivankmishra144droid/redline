import os
from contextlib import closing

from flask import Flask, abort, g, jsonify, render_template, request

import db
import queries


def create_app(db_path=None):
    app = Flask(__name__)
    app.config["DB_PATH"] = db_path or os.environ.get("SPRINT_DB", db.DEFAULT_DB)

    with closing(db.connect(app.config["DB_PATH"])) as conn:
        db.init_db(conn)

    def get_db():
        if "db" not in g:
            g.db = db.connect(app.config["DB_PATH"])
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            abort(400, "expected a JSON object")
        return data

    def sprint_or_404(sprint_id):
        row = get_db().execute("SELECT * FROM sprints WHERE id = ?", (sprint_id,)).fetchone()
        if row is None:
            abort(404, "sprint not found")
        return row

    @app.errorhandler(400)
    @app.errorhandler(404)
    def json_error(err):
        return jsonify(error=err.description), err.code

    @app.get("/")
    def board():
        return render_template("index.html")

    @app.get("/reports")
    def reports_page():
        conn = get_db()
        return render_template("reports.html",
                               reports=[queries.run_report(conn, r) for r in queries.REPORTS])

    @app.get("/api/reports/<key>")
    def report_json(key):
        report = next((r for r in queries.REPORTS if r["key"] == key), None)
        if report is None:
            abort(404, "unknown report")
        return jsonify(queries.run_report(get_db(), report))

    # ---- sprints -------------------------------------------------------

    @app.get("/api/sprints")
    def list_sprints():
        rows = get_db().execute(
            """SELECT s.*,
                      COALESCE(SUM(t.points), 0) AS committed,
                      COALESCE(SUM(CASE WHEN t.status = 'done' THEN t.points END), 0) AS done
               FROM sprints s LEFT JOIN tasks t ON t.sprint_id = s.id
               GROUP BY s.id ORDER BY s.start_date"""
        ).fetchall()
        return jsonify([dict(r) for r in rows])

    @app.post("/api/sprints")
    def create_sprint():
        data = body()
        for field in ("name", "start_date", "end_date"):
            if not data.get(field):
                abort(400, f"{field} is required")
        if data["end_date"] < data["start_date"]:
            abort(400, "end_date must be on or after start_date")
        conn = get_db()
        cur = conn.execute(
            "INSERT INTO sprints (name, goal, start_date, end_date) VALUES (?, ?, ?, ?)",
            (data["name"], data.get("goal"), data["start_date"], data["end_date"]),
        )
        conn.commit()
        return jsonify(dict(sprint_or_404(cur.lastrowid))), 201

    @app.get("/api/sprints/<int:sprint_id>")
    def get_sprint(sprint_id):
        sprint = dict(sprint_or_404(sprint_id))
        tasks = get_db().execute(
            """SELECT t.*,
                      (SELECT MAX(changed_at) FROM status_history h WHERE h.task_id = t.id) AS status_since
               FROM tasks t WHERE t.sprint_id = ? ORDER BY t.id""", (sprint_id,)
        ).fetchall()
        sprint["tasks"] = [dict(t) for t in tasks]
        sprint["committed"] = sum(t["points"] for t in tasks)
        sprint["done"] = sum(t["points"] for t in tasks if t["status"] == "done")
        return jsonify(sprint)

    @app.get("/api/sprints/<int:sprint_id>/burndown")
    def sprint_burndown(sprint_id):
        return jsonify(queries.burndown(get_db(), sprint_or_404(sprint_id)))

    @app.delete("/api/sprints/<int:sprint_id>")
    def delete_sprint(sprint_id):
        sprint_or_404(sprint_id)
        conn = get_db()
        conn.execute("DELETE FROM sprints WHERE id = ?", (sprint_id,))
        conn.commit()
        return "", 204

    # ---- tasks ---------------------------------------------------------

    def task_or_404(task_id):
        row = get_db().execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            abort(404, "task not found")
        return row

    def parse_points(value):
        try:
            points = int(value)
        except (TypeError, ValueError):
            abort(400, "points must be an integer")
        if points < 0:
            abort(400, "points must be >= 0")
        return points

    @app.post("/api/sprints/<int:sprint_id>/tasks")
    def create_task(sprint_id):
        sprint_or_404(sprint_id)
        data = body()
        if not data.get("title"):
            abort(400, "title is required")
        status = data.get("status", "todo")
        if status not in db.STATUSES:
            abort(400, f"status must be one of {db.STATUSES}")
        conn = get_db()
        task_id = db.add_task(
            conn, sprint_id, data["title"], parse_points(data.get("points", 1)),
            data.get("assignee") or None, status,
        )
        conn.commit()
        return jsonify(dict(task_or_404(task_id))), 201

    @app.patch("/api/tasks/<int:task_id>")
    def update_task(task_id):
        task_or_404(task_id)
        data = body()
        conn = get_db()
        if "title" in data:
            if not data["title"]:
                abort(400, "title cannot be empty")
            conn.execute("UPDATE tasks SET title = ? WHERE id = ?", (data["title"], task_id))
        if "points" in data:
            conn.execute("UPDATE tasks SET points = ? WHERE id = ?",
                         (parse_points(data["points"]), task_id))
        if "assignee" in data:
            conn.execute("UPDATE tasks SET assignee = ? WHERE id = ?",
                         (data["assignee"] or None, task_id))
        if "status" in data:
            if data["status"] not in db.STATUSES:
                abort(400, f"status must be one of {db.STATUSES}")
            db.move_task(conn, task_id, data["status"])
        conn.commit()
        return jsonify(dict(task_or_404(task_id)))

    @app.post("/api/tasks/<int:task_id>/move")
    def move_task(task_id):
        status = body().get("status")
        if status not in db.STATUSES:
            abort(400, f"status must be one of {db.STATUSES}")
        conn = get_db()
        if not db.move_task(conn, task_id, status):
            abort(404, "task not found")
        conn.commit()
        return jsonify(dict(task_or_404(task_id)))

    @app.delete("/api/tasks/<int:task_id>")
    def delete_task(task_id):
        task_or_404(task_id)
        conn = get_db()
        conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        conn.commit()
        return "", 204

    @app.get("/api/tasks/<int:task_id>/history")
    def task_history(task_id):
        task_or_404(task_id)
        rows = get_db().execute(
            "SELECT status, changed_at FROM status_history WHERE task_id = ? ORDER BY changed_at, id",
            (task_id,),
        ).fetchall()
        return jsonify([dict(r) for r in rows])

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, port=int(os.environ.get("PORT", 5000)))
