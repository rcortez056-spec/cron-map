# cron-map

![tests](https://github.com/rcortez056-spec/cron-map/actions/workflows/tests.yml/badge.svg)

Draw a crontab as a week map, and find the jobs that fire at the same moment.

## The problem

Cron lines are hard to read (`*/15 * * * *`, `30 6 * * 1-5`), and nothing tells you when many of them land on the same minute. Backups, log rotation and syncs that all start at `02:00` fight for disk, CPU and database connections. Servers slow down and jobs fail, and the cause is invisible until you lay the whole week out.

cron-map reads a crontab, works out every run in a window of days, and shows:

- jobs that **start in the same minute**
- jobs whose **runs overlap** (when you say how long each takes)
- the **busiest moment** of the week
- a **suggested minute change** for jobs that can be moved safely
- an **interactive week map** where you drag a slider to shift a job and watch the crowding change

Python 3.9+, no dependencies.

## Run it

```
python -m cronmap examples/crontab.txt --suggest
python -m cronmap examples/crontab.txt --html report.html
python -m cronmap examples/crontab.txt --fail-on-collision   # exit 1 for CI
crontab -l | python -m cronmap - --format json
```

Options: `--start YYYY-MM-DD` (default today), `--days N` (default 7), `--system` (file has a user column), `--format text|json`.

To tell it how long a job takes, add a trailing comment:

```
0 2 * * *  /usr/local/bin/backup.sh   # runs=45m name=nightly-backup
```

## Real output

This is the output for the file in `examples/`:

```
cron-map: crontab.txt  (7 days from 2026-12-14)
8 jobs, 868 runs in the window
skipped line 12: @reboot has no clock time

  nightly-backup       daily at 02:00     runs  45m  (7 in window)
  rotate-logs.sh       daily at 02:00     runs   5m  (7 in window)
  db-vacuum.sh         daily at 02:15     runs  30m  (7 in window)
  sync-inventory.sh    every 15 minutes   runs   2m  (672 in window)
  refresh-cache.sh     hourly at :00      runs   3m  (168 in window)
  weekday-reports      weekdays at 06:30  runs  20m  (5 in window)
  weekly-cleanup.sh    Sundays at 03:00   runs  60m  (1 in window)
  monthly-invoices.sh  0 4 15 * *         runs  90m  (1 in window)

START TOGETHER (same minute)
...
```

Live demo of the interactive map: https://cron-map-examples.vercel.app

The same file is in the repo at `examples/report.html`.

## In CI

`--fail-on-collision` exits 1 when jobs start together or known runs overlap, and 2 when the file cannot be read or has a bad line (reported with its line number).

## Honest limits

- Overlaps are only found for jobs with a `runs=` note. Without it, a job counts as running for one minute.
- Clock times are as written; time zones, `CRON_TZ` and daylight saving changes are not handled.
- `@reboot` lines are skipped. Environment lines are ignored.
- Day-of-month and day-of-week follow the usual cron rule: if both are restricted, either one matching is enough.
- `runs=` and `name=` are this tool's own comment convention, not part of cron.
- Suggestions only move jobs whose minute is a single number, and only avoid sharing a start minute with another job. They do not rewrite your crontab, and a nudge of a minute or two is a starting point, not a tuned schedule.
- It cannot tell you how heavy a job is, only when it starts and, if you tell it, how long it runs.

## License

MIT
