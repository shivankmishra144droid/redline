# Redline

Students send a short update every week and submit work for review. Their prof sees who is stuck,
who has gone quiet and who is likely to miss the deadline, all on one page.

**Stack:** Python · Flask · SQLite · plain HTML, CSS and JavaScript. No build step, no chart library.

**Live demo:** https://sprint-tracker-7s8v.onrender.com. Pick teacher or student to look around.

> Hosted on Render's free tier: the first visit after ~15 idle minutes takes about a minute
> to wake up. The demo resets on every restart, so feel free to change things.

![The prof's home page](docs/home.jpg)
![A project](docs/project.jpg)
![Reports](docs/reports.jpg)

_Screenshots use the demo data. Everyone in it is made up._

## What it does

- **Weekly updates.** Students write what they did, what's next and what's blocking them. The prof
  marks each one read and can comment. Missed weeks stay visible in the project's log.
- **Reviews.** Deliverables move through five statuses. Only the student can submit, only the prof
  can approve, and the server checks both.
- **A home page sorted by who needs help:** stuck, waiting for approval, overdue, missed updates,
  then everyone else. Each student appears once.
- **A finish forecast.** 10,000 simulated futures turn a project's own past weeks into
  "75% chance of finishing by Feb 14".
- **Slow work is flagged** when it stays in a step longer than 85% of past work did.

## Run it

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1      # PowerShell; Git Bash: source .venv/Scripts/activate; macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python seed.py                  # wipes redline.db and fills it with demo data
python app.py                   # http://localhost:5000
```

Run the tests with `python -m unittest discover -s tests`.
Set `REDLINE_DB=path/to/file.db` to use a different database.

## How it works

```
users ──< projects ──< deliverables ──< status_history
                  └──< weekly_updates      comments belong to a deliverable or an update
```

`status_history` gets one row every time a deliverable enters a status. The burndown, the forecast
and the waiting times are all queries over it, so nothing is counted twice or kept in sync by hand.

### Statuses

`to do → in progress → submitted → approved`, with `changes requested` leading back to `submitted`.
The allowed moves for each role are one table in [`db.py`](db.py). The API enforces it, and also
sends it to the page, so buttons and drag-and-drop follow the same rules.

### Forecast ([`forecast.py`](forecast.py))

1. Count the deliverables approved in each full week of the project, including weeks with none.
2. Replay the future: draw random past weeks until nothing is left. Do that 10,000 times.
3. The share of replays that end by the deadline is the chance of finishing on time.

It says "not enough history" below 4 full weeks or 3 approvals, and never claims 0% or 100%.
Its main limits: it assumes the coming weeks look like the past ones, and it counts deliverables
without looking at their weight. The tests check it against cases with a known exact answer.

### Home page

One SQL query puts every project in exactly one group ([`HOME_SQL`](queries.py)). Weeks run Monday
to Sunday in UTC. A project's first partial week never counts as missed.

### Permissions

There is no real login yet: the start page asks who you are and believes you, so don't put private
data in it. Everything after that is enforced on the server. Every route needs someone chosen unless
it is on a short public list, and a test walks the whole route map to prove it. A project you aren't
part of returns 404, so its existence isn't revealed.
Session cookies are `SameSite=Lax` and the API accepts only JSON, which blocks cross-site requests.

### API

| Method | Path | Who |
|--------|------|-----|
| POST | `/api/projects` | prof; also adds the student |
| GET | `/api/projects/<id>` | both; everything the project page shows |
| POST | `/api/projects/<id>/deliverables` | both |
| POST | `/api/deliverables/<id>/move` | both, within the allowed moves |
| DELETE | `/api/deliverables/<id>` | prof; student only before work starts |
| PUT | `/api/projects/<id>/updates/<monday>` | student, current week only |
| POST | `/api/updates/<id>/read` | prof |
| POST | `/api/deliverables/<id>/comments`, `/api/updates/<id>/comments` | both |

## Deploy

[`render.yaml`](render.yaml) is a Render Blueprint for the demo. It reseeds on start because the free
plan has no permanent disk. Before real use, remove `seed.py` from the start command and keep the
database on a persistent disk.

## Background

Redline started as a sprint tracker (`v0.1`) and was rebuilt around how a prof supervises student
projects. The board, burndown and status history carried over.
