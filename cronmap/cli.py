import argparse
import datetime
import os
import sys

from .analyze import analyze, problem_count
from .parse import CronError, parse_crontab
from .render_html import to_html
from .render_text import to_json, to_text
from .suggest import suggest


def build_parser():
    p = argparse.ArgumentParser(
        prog="cronmap",
        description="Draw a crontab as a week map and find jobs that collide.",
    )
    p.add_argument("crontab", help="a crontab file, or - to read from standard input")
    p.add_argument("--start", metavar="YYYY-MM-DD", help="first day of the window (default: today)")
    p.add_argument("--days", type=int, default=7, help="how many days to map (default: 7)")
    p.add_argument("--system", action="store_true", help="the file has a user column (like /etc/crontab)")
    p.add_argument("--suggest", action="store_true", help="propose minute changes that stagger colliding jobs")
    p.add_argument("--format", choices=("text", "json"), default="text", help="terminal output (default: text)")
    p.add_argument("--html", metavar="FILE", help="also write an interactive week map to FILE")
    p.add_argument(
        "--fail-on-collision",
        action="store_true",
        help="exit 1 if jobs start together or known runs overlap (for CI)",
    )
    return p


def _read(path):
    if path == "-":
        return sys.stdin.read(), "stdin"
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read(), os.path.basename(path)


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.days < 1 or args.days > 31:
        sys.stderr.write("cronmap: --days must be between 1 and 31\n")
        return 2
    try:
        start = (
            datetime.date.fromisoformat(args.start) if args.start else datetime.date.today()
        )
    except ValueError:
        sys.stderr.write("cronmap: --start must look like 2026-12-14\n")
        return 2
    try:
        text, label = _read(args.crontab)
        jobs, skipped = parse_crontab(text, system=args.system)
    except (OSError, UnicodeDecodeError) as err:
        sys.stderr.write("cronmap: cannot read %s: %s\n" % (args.crontab, err))
        return 2
    except CronError as err:
        sys.stderr.write("cronmap: %s\n" % err)
        return 2

    result = analyze(jobs, start, args.days)
    plan = suggest(jobs, start, args.days) if args.suggest else None

    if args.format == "json":
        sys.stdout.write(to_json(jobs, skipped, result, plan, label) + "\n")
    else:
        sys.stdout.write(to_text(jobs, skipped, result, plan, label))

    if args.html:
        try:
            with open(args.html, "w", encoding="utf-8") as handle:
                handle.write(to_html(jobs, result, suggest(jobs, start, args.days), label))
        except OSError as err:
            sys.stderr.write("cronmap: cannot write %s: %s\n" % (args.html, err))
            return 2

    if args.fail_on_collision and problem_count(result):
        return 1
    return 0
