import datetime
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

from cronmap.analyze import analyze
from cronmap.cli import main
from cronmap.parse import CronError, parse_crontab, parse_duration, parse_field
from cronmap.render_html import to_html
from cronmap.render_text import describe
from cronmap.schedule import firings
from cronmap.suggest import suggest

MON = datetime.date(2026, 12, 14)  # a Monday
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLE = os.path.join(ROOT, "examples", "crontab.txt")


def jobs_of(text, **kw):
    return parse_crontab(text, **kw)[0]


class FieldTests(unittest.TestCase):
    def test_star_list_range_step(self):
        self.assertEqual(parse_field("*/15", 0, 59, None, "m"), {0, 15, 30, 45})
        self.assertEqual(parse_field("1,5,9", 0, 59, None, "m"), {1, 5, 9})
        self.assertEqual(parse_field("1-3", 0, 59, None, "m"), {1, 2, 3})
        self.assertEqual(parse_field("0-30/10", 0, 59, None, "m"), {0, 10, 20, 30})

    def test_bad_values(self):
        for bad in ("60", "a", "5-1", "*/0", "1,,2", "5/2"):
            with self.assertRaises(CronError, msg=bad):
                parse_field(bad, 0, 59, None, "minute")

    def test_names_and_dow7(self):
        j = jobs_of("0 0 * jan-mar mon-fri x")[0]
        self.assertEqual(j.months, frozenset({1, 2, 3}))
        self.assertEqual(j.dows, frozenset({1, 2, 3, 4, 5}))
        self.assertEqual(jobs_of("0 0 * * 7 x")[0].dows, frozenset({0}))

    def test_duration(self):
        self.assertEqual(parse_duration("45m"), 45)
        self.assertEqual(parse_duration("2h"), 120)
        self.assertEqual(parse_duration("1h30m"), 90)
        self.assertEqual(parse_duration("90s"), 2)
        self.assertEqual(parse_duration("20"), 20)
        with self.assertRaises(CronError):
            parse_duration("soon")


class ParseTests(unittest.TestCase):
    def test_error_has_line_number(self):
        with self.assertRaises(CronError) as ctx:
            parse_crontab("# hi\n\n99 * * * * cmd\n")
        self.assertIn("line 3", str(ctx.exception))

    def test_macros_and_reboot(self):
        jobs, skipped = parse_crontab("@daily a.sh\n@reboot b.sh\n@hourly c.sh\n")
        self.assertEqual([j.spec for j in jobs], ["0 0 * * *", "0 * * * *"])
        self.assertEqual(skipped[0][0], 2)

    def test_env_and_comments_skipped(self):
        jobs, _ = parse_crontab("PATH=/bin\nMAILTO=a@b.c\n# c\n0 1 * * * run.sh\n")
        self.assertEqual(len(jobs), 1)

    def test_annotation(self):
        j = jobs_of("0 2 * * * /bin/x.sh  # runs=45m name=nightly")[0]
        self.assertEqual((j.runs, j.name, j.command), (45, "nightly", "/bin/x.sh"))

    def test_plain_comment_not_annotation(self):
        j = jobs_of("0 2 * * * /bin/x.sh  # nightly job")[0]
        self.assertEqual(j.command, "/bin/x.sh # nightly job")

    def test_name_guess_skips_wrappers(self):
        self.assertEqual(jobs_of("0 1 * * * python3 /opt/a/report.py")[0].name, "report.py")
        self.assertEqual(jobs_of("0 1 * * * /usr/bin/backup.sh")[0].name, "backup.sh")

    def test_duplicate_names(self):
        jobs = jobs_of("0 1 * * * a.sh\n0 2 * * * a.sh\n")
        self.assertEqual([j.name for j in jobs], ["a.sh (line 1)", "a.sh (line 2)"])

    def test_system_user_column(self):
        j = jobs_of("0 1 * * * root /bin/x.sh\n", system=True)[0]
        self.assertEqual((j.user, j.command), ("root", "/bin/x.sh"))
        with self.assertRaises(CronError):
            parse_crontab("0 1 * * * root\n", system=True)

    def test_too_few_fields(self):
        with self.assertRaises(CronError):
            parse_crontab("0 1 * * *\n")


class ScheduleTests(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(len(firings(jobs_of("*/15 * * * * x")[0], MON, 1)), 96)
        self.assertEqual(len(firings(jobs_of("30 6 * * 1-5 x")[0], MON, 7)), 5)
        self.assertEqual(len(firings(jobs_of("0 3 * * 0 x")[0], MON, 7)), 1)

    def test_month_restriction(self):
        self.assertEqual(firings(jobs_of("0 0 * jan * x")[0], MON, 7), [])

    def test_dom_dow_or(self):
        # 15th (Tue) OR Sundays: Tue 12/15 and Sun 12/20
        f = firings(jobs_of("0 0 15 * 0 x")[0], MON, 7)
        self.assertEqual(sorted(t // 1440 for t in f), [1, 6])

    def test_dom_star_and(self):
        f = firings(jobs_of("0 0 * * 1 x")[0], MON, 7)
        self.assertEqual([t // 1440 for t in f], [0])

    def test_start_minutes(self):
        self.assertEqual(firings(jobs_of("5 1 * * * x")[0], MON, 2), [65, 1440 + 65])


class AnalyzeTests(unittest.TestCase):
    def test_collision(self):
        jobs = jobs_of("0 2 * * * a\n0 2 * * * b\n")
        r = analyze(jobs, MON, 3)
        self.assertEqual(len(r["collisions"]), 1)
        self.assertEqual(r["collisions"][0]["jobs"], [0, 1])
        self.assertEqual(len(r["collisions"][0]["times"]), 3)

    def test_no_collision(self):
        r = analyze(jobs_of("0 2 * * * a\n1 2 * * * b\n"), MON, 3)
        self.assertEqual(r["collisions"], [])

    def test_overlap_needs_runtime(self):
        a = jobs_of("0 2 * * * a  # runs=30m\n15 2 * * * b  # runs=5m\n")
        self.assertEqual(len(analyze(a, MON, 1)["overlaps"]), 1)
        b = jobs_of("0 2 * * * a\n15 2 * * * b\n")
        self.assertEqual(analyze(b, MON, 1)["overlaps"], [])

    def test_back_to_back_is_not_overlap(self):
        a = jobs_of("0 2 * * * a  # runs=15m\n15 2 * * * b  # runs=5m\n")
        self.assertEqual(analyze(a, MON, 1)["overlaps"], [])

    def test_self_overlap(self):
        a = jobs_of("*/10 * * * * a  # runs=25m\n")
        self.assertTrue(analyze(a, MON, 1)["self_overlaps"])

    def test_peak(self):
        r = analyze(jobs_of("0 2 * * * a\n0 2 * * * b\n0 2 * * * c\n"), MON, 1)
        self.assertEqual(r["peak"], {"jobs": 3, "minute": 120})


class SuggestTests(unittest.TestCase):
    def test_second_job_moves(self):
        jobs = jobs_of("0 2 * * * a\n0 2 * * * b\n")
        plan = suggest(jobs, MON, 3)
        self.assertEqual(len(plan["changes"]), 1)
        c = plan["changes"][0]
        self.assertEqual((c["line"], c["new_spec"]), (2, "1 2 * * *"))

    def test_pattern_job_stays_and_other_moves(self):
        jobs = jobs_of("0 * * * * a\n*/15 * * * * b\n")
        plan = suggest(jobs, MON, 1)
        self.assertEqual([c["line"] for c in plan["changes"]], [1])

    def test_two_patterns_unresolved(self):
        plan = suggest(jobs_of("*/15 * * * * a\n*/5 * * * * b\n"), MON, 1)
        self.assertEqual(plan["changes"], [])
        self.assertEqual(len(plan["unresolved"]), 1)

    def test_applying_changes_removes_collisions(self):
        jobs = jobs_of(open(EXAMPLE).read())
        plan = suggest(jobs, MON, 7)
        for c in plan["changes"]:
            j = jobs[c["job"]]
            j.minutes = frozenset([c["to_minute"]])
            j.fields = c["new_spec"].split()
        self.assertEqual(analyze(jobs, MON, 7)["collisions"], [])


class DescribeTests(unittest.TestCase):
    def test_describe(self):
        cases = {
            "*/5 * * * * x": "every 5 minutes",
            "* * * * * x": "every minute",
            "7 * * * * x": "hourly at :07",
            "30 6 * * * x": "daily at 06:30",
            "30 6 * * 1-5 x": "weekdays at 06:30",
            "30 6 * * 6,0 x": "weekends at 06:30",
            "0 3 * * 0 x": "Sundays at 03:00",
            "0 4 15 * * x": "0 4 15 * *",
        }
        for line, want in cases.items():
            self.assertEqual(describe(jobs_of(line)[0]), want, line)


class RenderTests(unittest.TestCase):
    def embedded(self, page):
        m = re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S)
        return json.loads(m.group(1))

    def test_html_embeds_valid_json(self):
        jobs = jobs_of(open(EXAMPLE).read())
        r = analyze(jobs, MON, 7)
        data = self.embedded(to_html(jobs, r, suggest(jobs, MON, 7), "crontab.txt"))
        self.assertEqual(len(data["jobs"]), 8)
        self.assertEqual(data["days"], 7)

    def test_html_escapes_hostile_names(self):
        evil = "</script><img src=x onerror=alert(1)>"
        jobs = jobs_of("0 1 * * * x  # name=%s\n" % "A")
        jobs[0].name = evil
        r = analyze(jobs, MON, 1)
        page = to_html(jobs, r, suggest(jobs, MON, 1), evil)
        self.assertEqual(page.count("</script>"), 2)  # data tag + code tag only
        self.assertNotIn("<img src=x", page)
        self.assertEqual(self.embedded(page)["jobs"][0]["name"], evil)


class CliTests(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        old = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = out, err
        try:
            code = main(list(argv))
        finally:
            sys.stdout, sys.stderr = old
        return code, out.getvalue(), err.getvalue()

    def test_example_fails_on_collision(self):
        code, out, _ = self.run_cli(EXAMPLE, "--start", "2026-12-14", "--fail-on-collision")
        self.assertEqual(code, 1)
        self.assertIn("START TOGETHER", out)

    def test_clean_file_passes(self):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write("0 1 * * * a.sh\n5 1 * * * b.sh\n")
        try:
            code, out, _ = self.run_cli(f.name, "--start", "2026-12-14", "--fail-on-collision")
            self.assertEqual(code, 0)
            self.assertIn("No jobs start together", out)
        finally:
            os.unlink(f.name)

    def test_json_output(self):
        code, out, _ = self.run_cli(EXAMPLE, "--start", "2026-12-14", "--format", "json", "--suggest")
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertTrue(data["suggestions"]["changes"])
        self.assertEqual(len(data["jobs"]), 8)

    def test_errors_exit_2(self):
        self.assertEqual(self.run_cli("/no/such/file")[0], 2)
        self.assertEqual(self.run_cli(EXAMPLE, "--start", "nope")[0], 2)
        self.assertEqual(self.run_cli(EXAMPLE, "--days", "0")[0], 2)
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write("99 * * * * x\n")
        try:
            code, _, err = self.run_cli(f.name)
            self.assertEqual(code, 2)
            self.assertIn("line 1", err)
        finally:
            os.unlink(f.name)

    def test_html_file_written(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.html")
            code, _, _ = self.run_cli(EXAMPLE, "--start", "2026-12-14", "--html", p)
            self.assertEqual(code, 0)
            self.assertIn("Cron week map", open(p, encoding="utf-8").read())

    def test_module_entrypoint(self):
        r = subprocess.run([sys.executable, "-m", "cronmap", EXAMPLE, "--start", "2026-12-14"],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("8 jobs", r.stdout)


if __name__ == "__main__":
    unittest.main()
