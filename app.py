import os
import secrets
from contextlib import closing
from datetime import date, timedelta
from urllib.parse import urlsplit

from flask import Flask, abort, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash

import db
import forecast
import queries

PUBLIC = {"login", "healthz", "static"}
MAX_TEXT = 5000
DEMO_LOGINS = {"prof": "prof@demo.test", "student": "asha@demo.test"}
# Checked when the email is unknown, so a wrong email takes as long as a wrong password.
NO_USER_HASH = generate_password_hash(secrets.token_hex())


def create_app(db_path=None):
    app = Flask(__name__)
    app.config.update(
        DB_PATH=db_path or os.environ.get("REDLINE_DB", db.DEFAULT_DB),
        SECRET_KEY=os.environ.get("SECRET_KEY") or ("dev" if __name__ == "__main__" else secrets.token_hex()),
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE="RENDER" in os.environ,
    )
    with closing(db.connect(app.config["DB_PATH"])) as conn:
        db.init_db(conn)

    def get_db():
        if "db" not in g:
            g.db = db.connect(app.config["DB_PATH"])
        return g.db

    def one(sql, *params):
        return get_db().execute(sql, params).fetchone()

    @app.teardown_appcontext
    def close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    # ---- who can do what -------------------------------------------------

    @app.before_request
    def require_login():
        """Every route needs a login unless it is listed in PUBLIC."""
        g.user = None
        if request.endpoint == "healthz":
            return None
        if "user_id" in session:
            g.user = one("SELECT id, name, role FROM users WHERE id = ?", session["user_id"])
        if g.user is None and request.endpoint not in PUBLIC:
            if request.path.startswith("/api/"):
                abort(401, "Please log in.")
            return redirect(url_for("login"))
        # Other sites can't send JSON here without permission, so this blocks forged requests.
        if request.path.startswith("/api/") and request.method != "GET" and not request.is_json:
            abort(400, "expected JSON")
        return None

    def require_role(role):
        if g.user["role"] != role:
            abort(403, f"Only the {'prof' if role == 'prof' else 'student'} can do this.")

    def project_or_404(project_id):
        """The project, if the signed-in user is its student or its prof."""
        row = one("""SELECT p.*, s.name AS student, f.name AS prof
                       FROM projects p JOIN users s ON s.id = p.student_id JOIN users f ON f.id = p.prof_id
                      WHERE p.id = ? AND ? IN (p.student_id, p.prof_id)""", project_id, g.user["id"])
        return row or abort(404, "project not found")

    def deliverable_or_404(deliverable_id):
        row = one("SELECT * FROM deliverables WHERE id = ?", deliverable_id) or abort(404, "deliverable not found")
        project_or_404(row["project_id"])
        return row

    def update_or_404(update_id):
        row = one("SELECT * FROM weekly_updates WHERE id = ?", update_id) or abort(404, "update not found")
        project_or_404(row["project_id"])
        return row

    # ---- input -----------------------------------------------------------

    def text(field, required=True, limit=MAX_TEXT):
        data = request.get_json(silent=True)
        value = data.get(field) if isinstance(data, dict) else None
        value = value.strip() if isinstance(value, str) else ""
        if required and not value:
            abort(400, f"{field} is required")
        if len(value) > limit:
            abort(400, f"{field} is longer than {limit} characters")
        return value

    def day(field):
        try:
            return date.fromisoformat(text(field))
        except ValueError:
            abort(400, f"{field} must be a date")

    def link(field):
        value = text(field, limit=2000)
        try:
            parts = urlsplit(value)
        except ValueError:
            parts = None
        if not parts or parts.scheme not in ("http", "https") or not parts.netloc:
            abort(400, "The link must start with http:// or https://")
        return value

    @app.errorhandler(HTTPException)
    def show_error(err):
        if request.path.startswith("/api/"):
            return jsonify(error=err.description), err.code
        return render_template("error.html", error=err), err.code

    # ---- pages -----------------------------------------------------------

    @app.get("/healthz")
    def healthz():
        return jsonify(ok=True)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        error = None
        if request.method == "POST":
            user = one("SELECT * FROM users WHERE email = ?", request.form.get("email", "").strip())
            matches = check_password_hash(user["password_hash"] if user else NO_USER_HASH,
                                          request.form.get("password", ""))
            if user and matches:
                session.clear()
                session["user_id"] = user["id"]
                return redirect(url_for("home"))
            error = "Email or password is wrong."
        elif g.user:
            return redirect(url_for("home"))
        demo = one("SELECT 1 FROM users WHERE email = ?", DEMO_LOGINS["prof"])
        return render_template("login.html", error=error, demo=DEMO_LOGINS if demo else None), 401 if error else 200

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/")
    def home():
        conn = get_db()
        if g.user["role"] == "student":
            rows = conn.execute("SELECT * FROM projects WHERE student_id = ? ORDER BY start_date DESC",
                                (g.user["id"],)).fetchall()
            if len(rows) == 1:
                return redirect(url_for("project_page", project_id=rows[0]["id"]))
            return render_template("home_student.html", projects=rows)
        today = db.today()
        rows = queries.home(conn, g.user["id"], today)
        for row in rows:
            row["forecast"] = forecast.for_project(conn, row, today)
        running = [r for r in rows if not r["finished"] and r["start_date"] <= today.isoformat() <= r["end_date"]]
        monday = db.week_start(today)
        return render_template(
            "home_prof.html", total=len(rows), running=len(running), reported=sum(r["reported"] for r in running),
            as_date=lambda ts: date.fromisoformat(ts[:10]),
            groups=[(key, title, [r for r in rows if r["attention"] == key]) for key, title in queries.GROUPS],
            monday=monday, sunday=monday + timedelta(days=6), today=today)

    @app.get("/projects/<int:project_id>")
    def project_page(project_id):
        return render_template("project.html", project=project_or_404(project_id))

    @app.get("/reports")
    def reports_page():
        require_role("prof")
        return render_template("reports.html", reports=[
            queries.run_report(get_db(), key, g.user["id"]) for key in queries.REPORTS])

    # ---- projects --------------------------------------------------------

    @app.post("/api/projects")
    def create_project():
        """Create a project, and an account for its student if the email is new."""
        require_role("prof")
        title, goal, name, email = text("title", limit=200), text("goal", False), text("student_name", limit=200), text("student_email", limit=200)
        start, end = day("start_date"), day("end_date")
        if end < start:
            abort(400, "The last day is before the first day.")
        if "@" not in email:
            abort(400, "That email doesn't look right.")
        conn, password = get_db(), None
        student = one("SELECT id, role FROM users WHERE email = ?", email)
        if student and student["role"] != "student":
            abort(400, "That email belongs to a prof.")
        if student:
            student_id = student["id"]
        else:
            password = secrets.token_urlsafe(9)
            student_id = db.add_user(conn, name, email, password, "student")
        project_id = db.add_project(conn, title, goal, start.isoformat(), end.isoformat(), student_id, g.user["id"])
        conn.commit()
        return jsonify(id=project_id, password=password), 201

    @app.get("/api/projects/<int:project_id>")
    def get_project(project_id):
        """Everything the project page shows."""
        project, conn, today = dict(project_or_404(project_id)), get_db(), db.today()

        def comments(column, owner_id):
            return [dict(r) for r in conn.execute(
                f"""SELECT c.body, c.created_at, u.name AS author, u.role FROM comments c
                      JOIN users u ON u.id = c.author_id WHERE c.{column} = ? ORDER BY c.id""", (owner_id,))]

        limits = queries.slow_limits(conn, project["prof_id"])
        deliverables = []
        for row in conn.execute(
                """SELECT d.*, julianday('now') - julianday((SELECT MAX(changed_at) FROM status_history h
                                                              WHERE h.deliverable_id = d.id)) AS days
                     FROM deliverables d WHERE project_id = ? ORDER BY d.id""", (project_id,)):
            deliverables.append({**dict(row), "days": int(row["days"]),
                                 "slow": row["days"] > limits.get(row["status"], float("inf")),
                                 "moves": db.allowed_moves(g.user["role"], row["status"]),
                                 "comments": comments("deliverable_id", row["id"])})

        # The weekly log: every week so far, newest first, with the gaps shown.
        updates = {r["week_start"]: {**dict(r), "comments": comments("update_id", r["id"])}
                   for r in conn.execute("SELECT * FROM weekly_updates WHERE project_id = ?", (project_id,))}
        start, end = date.fromisoformat(project["start_date"]), date.fromisoformat(project["end_date"])
        added = date.fromisoformat(project["created_at"][:10])
        this_week, first_due = db.week_start(today), db.week_start(max(start, added) + timedelta(days=6))
        weeks, week = [], db.week_start(min(today, end))
        while week >= db.week_start(start):
            key = week.isoformat()
            if key in updates or (first_due <= week < this_week):
                weeks.append({"week_start": key, "update": updates.get(key)})
            week -= timedelta(weeks=1)

        project.update(deliverables=deliverables, weeks=weeks, this_week=this_week.isoformat(),
                       can_report=start <= today <= end,
                       burndown=queries.burndown(conn, project, today),
                       forecast=forecast.for_project(conn, project, today))
        return jsonify(project)

    # ---- deliverables ------------------------------------------------------

    @app.post("/api/projects/<int:project_id>/deliverables")
    def create_deliverable(project_id):
        project_or_404(project_id)
        title, weight = text("title", limit=200), request.get_json().get("weight", 1)
        if type(weight) is not int or not 1 <= weight <= 100:
            abort(400, "weight must be a whole number from 1 to 100")
        conn = get_db()
        new_id = db.add_deliverable(conn, project_id, title, weight)
        conn.commit()
        return jsonify(id=new_id), 201

    @app.post("/api/deliverables/<int:deliverable_id>/move")
    def move_deliverable(deliverable_id):
        row = deliverable_or_404(deliverable_id)
        status, role = text("status"), g.user["role"]
        if status not in db.STATUSES:
            abort(400, f"status must be one of {db.STATUSES}")
        if not any(status in targets for targets in db.MOVES[role].values()):
            abort(403, f"A {role} can't do this.")
        # Checked before the link, so a stale page gets the real reason.
        if status not in db.allowed_moves(role, row["status"]):
            abort(409, "This deliverable changed since you opened it.")
        conn = get_db()
        try:
            db.move_deliverable(conn, deliverable_id, status, role, link("report_url") if status == "submitted" else None)
        except db.InvalidMove:
            abort(409, "This deliverable changed since you opened it.")
        conn.commit()
        return jsonify(status=status)

    @app.delete("/api/deliverables/<int:deliverable_id>")
    def delete_deliverable(deliverable_id):
        if deliverable_or_404(deliverable_id)["status"] != "todo" and g.user["role"] != "prof":
            abort(403, "Only the prof can delete work that has started.")
        conn = get_db()
        conn.execute("DELETE FROM deliverables WHERE id = ?", (deliverable_id,))
        conn.commit()
        return "", 204

    # ---- weekly updates and comments ---------------------------------------

    @app.put("/api/projects/<int:project_id>/updates/<week>")
    def save_update(project_id, week):
        project, today = project_or_404(project_id), db.today()
        require_role("student")
        done, next_, blockers = text("done"), text("next", False), text("blockers", False)
        if week != db.week_start(today).isoformat():
            abort(409, "That week has ended, so this wasn't sent. Copy your text, then reload the page.")
        if not project["start_date"] <= today.isoformat() <= project["end_date"]:
            abort(409, "This project isn't running right now.")
        conn = get_db()
        update_id = db.save_update(conn, project_id, week, done, next_, blockers)
        conn.commit()
        return jsonify(id=update_id)

    @app.post("/api/updates/<int:update_id>/read")
    def mark_read(update_id):
        update_or_404(update_id)
        require_role("prof")
        conn = get_db()
        # Only the version the prof saw: an edit since then stays unread.
        changed = conn.execute("UPDATE weekly_updates SET read_at = ? WHERE id = ? AND submitted_at = ?",
                               (db.now_ts(), update_id, text("submitted_at"))).rowcount
        if not changed:
            abort(409, "The student edited this update since you opened it.")
        conn.commit()
        return jsonify(ok=True)

    def add_comment(column, owner_id):
        conn = get_db()
        conn.execute(f"INSERT INTO comments ({column}, author_id, body) VALUES (?, ?, ?)",
                     (owner_id, g.user["id"], text("body")))
        conn.commit()
        return jsonify(ok=True), 201

    @app.post("/api/deliverables/<int:deliverable_id>/comments")
    def comment_on_deliverable(deliverable_id):
        return add_comment("deliverable_id", deliverable_or_404(deliverable_id)["id"])

    @app.post("/api/updates/<int:update_id>/comments")
    def comment_on_update(update_id):
        return add_comment("update_id", update_or_404(update_id)["id"])

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, port=int(os.environ.get("PORT", 5000)))
