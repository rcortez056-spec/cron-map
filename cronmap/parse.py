"""Read a crontab into jobs.

Supported: the five standard fields with lists (1,15), ranges (1-5), steps
(*/10, 0-30/5), month and weekday names (jan, mon), the @hourly / @daily /
@weekly / @monthly / @yearly macros, comment lines, and VAR=value lines (skipped).
@reboot lines are noted and skipped because they have no clock time.

Two optional notes can ride on a job line as a trailing comment:

    0 2 * * *  /usr/local/bin/backup.sh   # runs=45m name=nightly-backup

`runs` is how long the job takes (45m, 2h, 1h30m, 90s, or a bare number of
minutes). With it the tool can find jobs that overlap, not only jobs that start
together.
"""

import os
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

MONTH_NAMES = {n: i + 1 for i, n in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
DAY_NAMES = {n: i for i, n in enumerate("sun mon tue wed thu fri sat".split())}

MACROS = {
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
    "@monthly": "0 0 1 * *",
    "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@hourly": "0 * * * *",
}

WRAPPERS = ("python", "python3", "node", "bash", "sh", "ruby", "php", "perl", "env", "nice", "flock")

ENV_LINE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\s*=")
ANNOTATION = re.compile(r"\s+#\s*(.*(?:runs|name)=\S.*)$")
DURATION = re.compile(r"^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$")


class CronError(ValueError):
    pass


@dataclass
class Job:
    index: int
    line: int
    name: str
    command: str
    fields: List[str]  # the five fields exactly as written (macros expanded)
    minutes: frozenset
    hours: frozenset
    doms: frozenset
    months: frozenset
    dows: frozenset  # 0 = Sunday .. 6 = Saturday
    dom_star: bool
    dow_star: bool
    runs: Optional[int] = None  # minutes, if the crontab said how long it takes
    user: Optional[str] = None

    @property
    def spec(self):
        return " ".join(self.fields)


def _value(text, lo, hi, names, label):
    t = text.lower()
    if names and t in names:
        return names[t]
    if not t.isdigit():
        raise CronError("bad %s value %r" % (label, text))
    v = int(t)
    if v < lo or v > hi:
        raise CronError("%s value %d is outside %d-%d" % (label, v, lo, hi))
    return v


def parse_field(text, lo, hi, names, label, star_hi=None):
    values = set()
    for part in text.split(","):
        if part == "":
            raise CronError("empty item in %s field %r" % (label, text))
        step = 1
        base = part
        if "/" in part:
            base, step_text = part.split("/", 1)
            if not step_text.isdigit() or int(step_text) < 1:
                raise CronError("bad step %r in %s field" % (step_text, label))
            step = int(step_text)
        if base == "*":
            start, end = lo, (star_hi if star_hi is not None else hi)
        elif "-" in base:
            a, b = base.split("-", 1)
            start = _value(a, lo, hi, names, label)
            end = _value(b, lo, hi, names, label)
            if start > end:
                raise CronError("range %s in %s field runs backwards" % (base, label))
        else:
            if "/" in part:
                raise CronError("a step needs * or a range, got %r in %s field" % (part, label))
            start = end = _value(base, lo, hi, names, label)
        values.update(range(start, end + 1, step))
    return values


def parse_duration(text):
    """'45m' -> 45, '1h30m' -> 90, '90s' -> 2 (rounded up), '20' -> 20."""
    t = text.strip().lower()
    if t.isdigit():
        minutes = int(t)
    else:
        m = DURATION.match(t)
        if not t or not m or not any(m.groups()):
            raise CronError("bad runs value %r (try 45m, 2h or 1h30m)" % text)
        h, mi, s = (int(g) if g else 0 for g in m.groups())
        minutes = h * 60 + mi + (s + 59) // 60
    if minutes < 1:
        minutes = 1
    return minutes


def _guess_name(command):
    tokens = command.split()
    if not tokens:
        return "job"
    pick = tokens[0]
    if os.path.basename(pick) in WRAPPERS:
        for token in tokens[1:]:
            if not token.startswith("-") and "=" not in token:
                pick = token
                break
    name = os.path.basename(pick.strip("\"'")) or pick
    return name or "job"


def parse_job_line(raw, number, index, system=False):
    """Return a Job for one crontab line, or a string explaining why it was skipped."""
    line = raw.strip()
    tokens = line.split()
    if tokens[0].startswith("@"):
        macro = tokens[0].lower()
        if macro == "@reboot":
            return "@reboot has no clock time"
        if macro not in MACROS:
            raise CronError("unknown macro %s" % tokens[0])
        fields = MACROS[macro].split()
        rest = tokens[1:]
    else:
        if len(tokens) < 6:
            raise CronError("expected 5 time fields and a command")
        fields = tokens[:5]
        rest = tokens[5:]
    user = None
    if system:
        if len(rest) < 2:
            raise CronError("expected a user name and a command after the time fields")
        user, rest = rest[0], rest[1:]
    if not rest:
        raise CronError("no command after the time fields")
    command = " ".join(rest)

    runs = None
    explicit_name = None
    m = ANNOTATION.search(command)
    if m:
        note = m.group(1)
        command = command[: m.start()].rstrip()
        for key, value in re.findall(r"\b(runs|name)=(\S+)", note):
            if key == "runs":
                runs = parse_duration(value)
            else:
                explicit_name = value
    if not command:
        raise CronError("no command after the time fields")

    minutes = parse_field(fields[0], 0, 59, None, "minute")
    hours = parse_field(fields[1], 0, 23, None, "hour")
    doms = parse_field(fields[2], 1, 31, None, "day-of-month")
    months = parse_field(fields[3], 1, 12, MONTH_NAMES, "month")
    dows = {v % 7 for v in parse_field(fields[4], 0, 7, DAY_NAMES, "day-of-week", star_hi=6)}

    return Job(
        index=index,
        line=number,
        name=explicit_name or _guess_name(command),
        command=command,
        fields=fields,
        minutes=frozenset(minutes),
        hours=frozenset(hours),
        doms=frozenset(doms),
        months=frozenset(months),
        dows=frozenset(dows),
        dom_star=fields[2].startswith("*"),
        dow_star=fields[4].startswith("*"),
        runs=runs,
        user=user,
    )


def parse_crontab(text, system=False):
    """Parse crontab text. Returns (jobs, skipped) where skipped is [(line, reason)]."""
    jobs: List[Job] = []
    skipped: List[Tuple[int, str]] = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if ENV_LINE.match(line) and not re.match(r"^\S+\s+\S+\s+\S+\s+\S+\s+\S+\s", line):
            continue
        try:
            result = parse_job_line(raw, number, len(jobs), system=system)
        except CronError as err:
            raise CronError("line %d: %s" % (number, err))
        if isinstance(result, str):
            skipped.append((number, result))
        else:
            jobs.append(result)
    _make_names_unique(jobs)
    return jobs, skipped


def _make_names_unique(jobs):
    seen = {}
    for job in jobs:
        seen.setdefault(job.name, []).append(job)
    for name, group in seen.items():
        if len(group) > 1:
            for job in group:
                job.name = "%s (line %d)" % (name, job.line)
