"""Work out exactly when jobs fire inside a window of days."""

from datetime import timedelta


def fires_on_day(job, day):
    """Does this job run on this calendar date? (cron's day rules)

    If both day-of-month and day-of-week are restricted, either one matching is
    enough. If either starts with `*`, both must match.
    """
    if day.month not in job.months:
        return False
    dom_ok = day.day in job.doms
    dow_ok = ((day.weekday() + 1) % 7) in job.dows  # cron: 0 = Sunday
    if job.dom_star or job.dow_star:
        return dom_ok and dow_ok
    return dom_ok or dow_ok


def firings(job, start, days):
    """Minutes (counted from midnight of `start`) at which the job begins."""
    out = []
    for i in range(days):
        day = start + timedelta(days=i)
        if fires_on_day(job, day):
            base = i * 1440
            for h in sorted(job.hours):
                for m in sorted(job.minutes):
                    out.append(base + h * 60 + m)
    return out


def stamp(start, minute):
    """'Mon 12/14 02:00' for a minute offset from the window start."""
    day = start + timedelta(days=minute // 1440)
    within = minute % 1440
    return "%s %02d:%02d" % (day.strftime("%a %m/%d"), within // 60, within % 60)
