# Sprint Tracker

A tiny Jira-lite: sprints, tasks with story points, a three-column board, a burndown chart,
and a reports page that runs plain SQL against SQLite.

**Stack:** Python · Flask · SQLite · one HTML page with Chart.js. No auth, no build step.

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

## Status

Work in progress. Run instructions, screenshots and a retro are added as features land.
