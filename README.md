# Redline

A tiny Jira-lite: sprints, tasks with story points, a three-column board, a burndown chart,
and a reports page that runs plain SQL against SQLite.

**Stack:** Python · Flask · SQLite · plain HTML, CSS and JavaScript. No auth, no build step.

**Live demo:** https://sprint-tracker-7s8v.onrender.com · [Reports](https://sprint-tracker-7s8v.onrender.com/reports)

> Hosted on Render's free tier: the first visit after ~15 idle minutes takes about a minute
> to wake up. The demo reseeds on every restart, so feel free to move tasks around.

![Board](docs/board.jpg)
![Theme menu, Cobalt palette](docs/themes.jpg)
![Reports](docs/reports.jpg)

_Screenshots use the seed data._

## User stories

| # | As a… | I want to… | So that… |
|---|-------|-----------|----------|
| 1 | Scrum Master | create a sprint with a start and end date | the team has a time-boxed goal |
| 2 | Product Owner | add tasks with story points and an assignee to a sprint | the sprint backlog is sized and owned |
| 3 | Developer | move a task between todo / doing / done | the board reflects reality |
| 4 | Team | see sprint progress (points done vs. committed) | we know if we're on track |
| 5 | Scrum Master | see a burndown chart against an ideal line | I can spot risk mid-sprint |
| 6 | Team | see velocity across past sprints | we can plan the next sprint realistically |
| 7 | Scrum Master | list tasks stuck in "doing" for more than 3 days | I can unblock people at stand-up |

All seven are implemented in v0.1.

## Run it

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1      # PowerShell; Git Bash: source .venv/Scripts/activate; macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python seed.py                  # creates sprints.db with 4 sprints of realistic data
python app.py                   # http://localhost:5000
```

Run the tests with `python -m unittest discover -s tests`.
Set `SPRINT_DB=path/to/file.db` to use a different database.

**Deploy:** [`render.yaml`](render.yaml) is a Render Blueprint (free plan, reseeds on start, single
gunicorn worker so SQLite has one writer).

## How it works

```
sprints ──< tasks ──< status_history
```

| Table | Purpose |
|-------|---------|
| `sprints` | name, goal, start/end date |
| `tasks` | title, story points, status (`todo`/`doing`/`done`, enforced by a CHECK), assignee, sprint |
| `status_history` | one row every time a task enters a status, including its first one |

`status_history` is the source of truth for anything time-based. Every insert and status change
goes through `db.add_task` / `db.move_task`, so the history is always complete. From it:

- **Burndown** is a recursive CTE that generates each sprint day, then finds each task's latest
  status as of that day's end. Tasks added mid-sprint show up as scope increases instead of
  silently distorting the line.
  On the board, the part of a day's bar above the ideal line is coloured: that is how far
  behind pace the team was.
- **Velocity** counts points whose status was `done` *by the sprint's last day*, so work
  finished late doesn't inflate an old sprint.
- **Stuck tasks** uses the time of each task's *last* status change, not `created_at`.

All timestamps are stored as UTC `YYYY-MM-DD HH:MM:SS`, the same format SQLite's `datetime()`
returns. That keeps string comparisons like `changed_at <= datetime('now', '-3 days')` correct.

### Reports (`/reports`)

Each report is one SQL query in [`queries.py`](queries.py). The page shows the columns that answer the
question, with the full query under each one.

| Report | Question it answers |
|--------|---------------------|
| Velocity | How many points do we really finish per sprint? |
| Stuck over 3 days | Who needs help at stand-up today? |
| Points done | Is the work spread evenly? |
| Days from start to done | How long does a task take from start to done? |

### Themes

The Theme menu has four palettes (Redline, Ink, Cobalt, Pine), each in light and dark. They are
sets of CSS custom properties at the top of [`static/style.css`](static/style.css). To add one,
define its tokens there, then add its name in `static/theme.js` and `templates/base.html`.
The first name in `theme.js` is the default.

### API

| Method | Path | |
|--------|------|-|
| GET / POST | `/api/sprints` | list (with committed/done points) / create |
| GET / DELETE | `/api/sprints/<id>` | sprint with its tasks / delete (cascades) |
| GET | `/api/sprints/<id>/burndown` | labels, remaining, ideal, scope |
| POST | `/api/sprints/<id>/tasks` | create task |
| PATCH / DELETE | `/api/tasks/<id>` | edit title, points, assignee, status / delete |
| POST | `/api/tasks/<id>/move` | `{"status": "doing"}` |
| GET | `/api/tasks/<id>/history` | status changes |
| GET | `/api/reports/<key>` | `velocity`, `stuck`, `assignees`, `cycle_time` |

## How it was built

The work was split into small feature branches, each merged into `main` with `--no-ff` so every
feature shows up as one reviewable unit in `git log --graph`:

`feat/schema` → `feat/crud` → `feat/board` → `feat/burndown` → `feat/reports` → `feat/seed` → tag `v0.1`

The seed data is fictional: a five-person team over four two-week sprints. The active sprint,
"Sprint 4 · Build the sprint tracker", is demo data shaped like this project's backlog, not a
record of how it was actually built.

## Retro

> **Draft:** these notes are from the initial build. Replace them with your own retro after running a real sprint in the tool.

**What went well**
- Making `status_history` the single source of truth paid off. The burndown, velocity, cycle
  time and stuck reports are all just queries over it, with no extra bookkeeping.
- Tests landed with the API, burndown and reports branches. They pinned down the edge cases
  that matter for a burndown: tasks added mid-sprint, and days that haven't happened yet.

**What didn't**
- A timestamp mismatch (Python's `isoformat()` uses a `T`, SQLite's `datetime()` uses a space)
  would have quietly broken the stuck report. It's now one format everywhere, but that's a
  convention, not something the schema enforces.
- A database connection was opened without being closed, which only showed up on Windows,
  where a file can't be deleted while it's open. The tests caught it.

**What I'd change next**
- Carry unfinished tasks into the next sprint instead of leaving them in the old one.
- Add a backlog that isn't tied to a sprint, plus sprint planning against average velocity.
- Store the task order within a column, and add optimistic UI updates on drag.
- Use Alembic-style migrations once the schema starts changing.
