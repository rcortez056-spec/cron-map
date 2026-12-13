"""Terminal and JSON output."""

import json
import re

from .schedule import stamp

DAY_WORDS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


def describe(job):
    """A short plain-English reading of the schedule, or the raw fields."""
    mi, ho, dom, mo, dow = job.fields
    rest_star = dom == "*" and mo == "*" and dow == "*"
    if mi == "*" and ho == "*" and rest_star:
        return "every minute"
    m = re.match(r"^\*/(\d+)$", mi)
    if m and ho == "*" and rest_star:
        return "every %s minutes" % m.group(1)
    if mi.isdigit() and ho == "*" and rest_star:
        return "hourly at :%02d" % int(mi)
    if mi.isdigit() and ho.isdigit() and dom == "*" and mo == "*":
        at = "%02d:%02d" % (int(ho), int(mi))
        if dow == "*":
            return "daily at " + at
        if dow == "1-5":
            return "weekdays at " + at
        if dow in ("0,6", "6,0"):
            return "weekends at " + at
        if dow.isdigit() and int(dow) % 7 < 7:
            return "%ss at %s" % (DAY_WORDS[int(dow) % 7], at)
    return job.spec


def _times(start, times, limit=3):
    shown = ", ".join(stamp(start, t) for t in times[:limit])
    if len(times) > limit:
        shown += ", ... (%d times)" % len(times)
    return shown


def _names(jobs, idxs):
    return " + ".join(jobs[i].name for i in idxs)


def to_text(jobs, skipped, result, plan, label):
    start, days = result["start"], result["days"]
    end = stamp(start, days * 1440 - 1).split(" ")[1]
    lines = ["cron-map: %s  (%d day%s from %s)" % (label, days, "" if days == 1 else "s", start.isoformat())]
    total_runs = sum(len(v) for v in result["firings"].values())
    lines.append("%d job%s, %d run%s in the window" % (len(jobs), "" if len(jobs) == 1 else "s", total_runs, "" if total_runs == 1 else "s"))
    for number, why in skipped:
        lines.append("skipped line %d: %s" % (number, why))
    lines.append("")

    if not jobs:
        lines.append("No jobs found.")
        return "\n".join(lines) + "\n"

    name_w = max(len(j.name) for j in jobs)
    desc_w = max(len(describe(j)) for j in jobs)
    for j in jobs:
        runtime = "%dm" % j.runs if j.runs else "-"
        lines.append(
            "  %s  %s  runs %s  (%d in window)"
            % (j.name.ljust(name_w), describe(j).ljust(desc_w), runtime.rjust(4), len(result["firings"][j.index]))
        )
    lines.append("")

    col, ov, so = result["collisions"], result["overlaps"], result["self_overlaps"]
    if not (col or ov or so):
        lines.append("No jobs start together and no known runs overlap.")
    if col:
        lines.append("START TOGETHER (same minute)")
        for c in col:
            lines.append("  %s  at %s" % (_names(jobs, c["jobs"]), _times(start, c["times"])))
        lines.append("")
    if ov:
        lines.append("RUNS OVERLAP (needs runs= on both jobs)")
        for c in ov:
            lines.append("  %s  at %s" % (_names(jobs, c["jobs"]), _times(start, c["times"])))
        lines.append("")
    if so:
        lines.append("A JOB OVERLAPS ITSELF (runs longer than the gap before its next start)")
        for c in so:
            lines.append("  %s  at %s" % (jobs[c["job"]].name, _times(start, c["times"])))
        lines.append("")

    peak = result["peak"]
    if peak["jobs"]:
        lines.append("Busiest moment: %d job%s at %s" % (peak["jobs"], "" if peak["jobs"] == 1 else "s", stamp(start, peak["minute"])))

    if plan is not None:
        lines.append("")
        if plan["changes"]:
            lines.append("SUGGESTED CHANGES")
            for c in plan["changes"]:
                lines.append(
                    "  line %d (%s): %s  ->  %s"
                    % (c["line"], jobs[c["job"]].name, c["old_spec"], c["new_spec"])
                )
        else:
            lines.append("No changes to suggest.")
        for u in plan["unresolved"]:
            lines.append("  could not fix line %d (%s): %s" % (u["line"], jobs[u["job"]].name, u["why"]))
    return "\n".join(lines) + "\n"


def to_json(jobs, skipped, result, plan, label):
    start = result["start"]
    return json.dumps(
        {
            "file": label,
            "start": start.isoformat(),
            "days": result["days"],
            "jobs": [
                {
                    "name": j.name,
                    "line": j.line,
                    "schedule": j.spec,
                    "description": describe(j),
                    "runs_minutes": j.runs,
                    "runs_in_window": len(result["firings"][j.index]),
                }
                for j in jobs
            ],
            "skipped": [{"line": n, "why": w} for n, w in skipped],
            "start_together": [
                {"jobs": [jobs[i].name for i in c["jobs"]], "times": [stamp(start, t) for t in c["times"]]}
                for c in result["collisions"]
            ],
            "runs_overlap": [
                {"jobs": [jobs[i].name for i in c["jobs"]], "times": [stamp(start, t) for t in c["times"]]}
                for c in result["overlaps"]
            ],
            "self_overlap": [
                {"job": jobs[c["job"]].name, "times": [stamp(start, t) for t in c["times"]]}
                for c in result["self_overlaps"]
            ],
            "peak": {
                "jobs": result["peak"]["jobs"],
                "at": stamp(start, result["peak"]["minute"]) if result["peak"]["jobs"] else None,
            },
            "suggestions": None
            if plan is None
            else {
                "changes": [dict(c, name=jobs[c["job"]].name) for c in plan["changes"]],
                "unresolved": [dict(u, name=jobs[u["job"]].name) for u in plan["unresolved"]],
            },
        },
        indent=2,
    )
