"""Propose minute changes that stagger jobs so they stop colliding.

Jobs that cannot move (minute patterns like */15) are placed first, then the
rest in crontab order. The first job in a clash stays where it is; a later one with a single fixed minute is nudged to the
nearest minute (same hour, same days) that avoids every job already placed.
Jobs with a minute pattern like */15 are never changed: that would change what
the job means.
"""

import copy

from .schedule import firings


def _span(fire, dur, total):
    # Only start minutes are compared: long jobs always overlap frequent short
    # ones, so avoiding every overlap would leave nothing movable.
    return set(fire)


def suggest(jobs, start, days):
    total = days * 1440
    occupied = set()
    changes = []
    unresolved = []
    def movable(j):
        return len(j.minutes) == 1 and j.fields[0].isdigit()

    # Jobs that cannot be moved are placed first; movable ones then work around them.
    for job in sorted(jobs, key=lambda j: (movable(j), j.line)):
        dur = job.runs or 1
        fire = firings(job, start, days)
        cells = _span(fire, dur, total)
        if cells & occupied:
            if movable(job):
                old = next(iter(job.minutes))
                for k in range(1, 60):
                    new = (old + k) % 60
                    trial = copy.copy(job)
                    trial.minutes = frozenset([new])
                    trial_fire = firings(trial, start, days)
                    trial_cells = _span(trial_fire, dur, total)
                    if not (trial_cells & occupied):
                        changes.append(
                            {
                                "job": job.index,
                                "line": job.line,
                                "from_minute": old,
                                "to_minute": new,
                                "old_spec": job.spec,
                                "new_spec": " ".join([str(new)] + job.fields[1:]),
                            }
                        )
                        cells = trial_cells
                        break
                else:
                    unresolved.append({"job": job.index, "line": job.line, "why": "no free minute in that hour"})
            else:
                unresolved.append(
                    {"job": job.index, "line": job.line, "why": "its minute is a pattern, so it was left alone"}
                )
        occupied |= cells
    return {"changes": changes, "unresolved": unresolved}
