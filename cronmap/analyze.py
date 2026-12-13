"""Find jobs that start together, jobs whose runs overlap, and the busiest minute."""

from collections import defaultdict

from .schedule import firings


def analyze(jobs, start, days):
    total = days * 1440
    fire = {j.index: firings(j, start, days) for j in jobs}

    # 1. Jobs that begin in the very same minute.
    by_minute = defaultdict(list)
    for j in jobs:
        for s in fire[j.index]:
            by_minute[s].append(j.index)
    groups = defaultdict(list)
    for minute, idxs in by_minute.items():
        if len(idxs) > 1:
            groups[tuple(sorted(idxs))].append(minute)
    collisions = [
        {"jobs": list(key), "times": sorted(times)}
        for key, times in sorted(groups.items(), key=lambda kv: min(kv[1]))
    ]

    # 2. Runs that overlap, for jobs where the crontab says how long they take.
    spans = sorted(
        (s, s + j.runs, j.index) for j in jobs if j.runs for s in fire[j.index]
    )
    pairs = defaultdict(list)
    selfs = defaultdict(list)
    active = []
    for s, e, idx in spans:
        active = [a for a in active if a[0] > s]
        for a_end, a_idx, a_start in active:
            if a_idx == idx:
                selfs[idx].append(s)
            elif a_start != s:  # same start is already reported as a collision
                pairs[tuple(sorted((a_idx, idx)))].append(s)
        active.append((e, idx, s))
    overlaps = [
        {"jobs": list(key), "times": sorted(times)}
        for key, times in sorted(pairs.items(), key=lambda kv: min(kv[1]))
    ]
    self_overlaps = [
        {"job": idx, "times": sorted(times)} for idx, times in sorted(selfs.items())
    ]

    # 3. The busiest minute. A job with no stated runtime counts for its start minute.
    diff = [0] * (total + 1)
    for j in jobs:
        dur = j.runs or 1
        for s in fire[j.index]:
            diff[s] += 1
            diff[min(s + dur, total)] -= 1
    peak, peak_minute, level = 0, None, 0
    for minute in range(total):
        level += diff[minute]
        if level > peak:
            peak, peak_minute = level, minute

    return {
        "start": start,
        "days": days,
        "firings": fire,
        "collisions": collisions,
        "overlaps": overlaps,
        "self_overlaps": self_overlaps,
        "peak": {"jobs": peak, "minute": peak_minute},
    }


def problem_count(result):
    return len(result["collisions"]) + len(result["overlaps"]) + len(result["self_overlaps"])
