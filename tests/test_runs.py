"""Offline checks for the rows rendered from GitHub Actions responses."""

import importlib.util
import json
from pathlib import Path
import sys
import unittest
from urllib.parse import urlsplit


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "runback__app.py"
spec = importlib.util.spec_from_file_location("runback_app", SCRIPT)
app = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = app
spec.loader.exec_module(app)

REPO = "acme/widgets"
BRANCH = "main"


def run(number, result, name="Build", workflow=31, **changes):
    item = dict(
        id=50000000000 + 100 * workflow + number,
        workflow_id=workflow, name=name, head_branch=BRANCH, event="push",
        run_number=number, run_attempt=1, head_sha=f"{number:040x}",
        status="completed" if result else "in_progress", conclusion=result,
        created_at=f"2026-12-01T08:{number:02d}:00Z",
    )
    item.update(changes)
    return item


def job(**changes):
    item = dict(
        id=90000000011, run_id=50000003111, run_attempt=2,
        name="Linux", status="completed", conclusion="failure",
        started_at="2026-12-01T08:11:01Z", completed_at="2026-12-01T08:12:10Z",
        steps=[
            dict(number=1, name="Checkout", status="completed", conclusion="success"),
            dict(number=2, name="Verify exports", status="completed", conclusion="failure"),
            dict(number=3, name="Upload", status="completed", conclusion="skipped"),
        ],
    )
    item.update(changes)
    return item


def text(value):
    return json.dumps(value, ensure_ascii=False)


class RunRows(unittest.TestCase):
    def test_newest_number_wins_in_both_api_orders(self):
        older = run(9, "failure", run_attempt=4)
        newer = run(10, "success")
        for items in ([older, newer], [newer, older]):
            with self.subTest(first=items[0]["run_number"]):
                rows = app.runs(REPO, BRANCH, items)
                self.assertRegex(text(rows), r"(?i)\brecovered\b")

    def test_repeated_failure_is_distinct_from_new_failure(self):
        older = run(9, "failure")
        rows = app.runs(REPO, BRANCH, [run(10, "failure"), older])
        self.assertRegex(text(rows), r"(?i)still failing")
        rows = app.runs(REPO, BRANCH, [run(10, "failure"), run(9, "success")])
        self.assertRegex(text(rows), r"(?i)\bfailed\b")
        self.assertNotRegex(text(rows), r"(?i)still failing")

    def test_same_name_different_workflow_ids(self):
        rows = app.runs(REPO, BRANCH, [
            run(5, "success", workflow=41), run(4, "failure", workflow=13)
        ])
        builds = [r for r in rows if "Build" in text(r)]
        self.assertEqual(len(builds), 2)
        self.assertRegex(text(builds[0]), r"(?i)\bfailed\b")
        self.assertRegex(text(builds[1]), r"(?i)\bpassed\b")

    def test_newer_pending_or_cancelled_run_is_not_green(self):
        for result, expected in [(None, "Pending"), ("cancelled", "Cancelled")]:
            with self.subTest(expected=expected):
                rows = app.runs(REPO, BRANCH, [run(7, "success"), run(8, result)])
                self.assertIn(expected.lower(), text(rows).lower())
                self.assertNotRegex(text(rows), r"(?i)\brecovered\b")

    def test_untrusted_response_metadata_stays_out_of_every_row_field(self):
        item = run(11, "failure", actor={"login": "sample-actor"},
                   display_title="Private issue description",
                   head_commit={"message": "Private change summary",
                                "author": {"email": "example@example.com"}})
        rows = app.runs(REPO, BRANCH, [item])
        self.assertIn("Build", text(rows))
        for hidden in ("sample-actor", "Private issue", "Private change", "example@example.com"):
            self.assertNotIn(hidden, text(rows))

    def test_failed_run_has_a_launcher_safe_drill_target(self):
        rows = app.runs(REPO, BRANCH, [run(11, "failure", run_attempt=2)])
        targets = [r["nav"] for r in rows if "Build" in text(r) and "nav" in r]
        self.assertEqual(len(targets), 1)
        target = targets[0]
        for field in ("view", "arg"):
            self.assertRegex(target[field], r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}$")
            self.assertNotIn("..", target[field])

    def test_api_supplied_links_do_not_override_destinations(self):
        fake = "https://unrelated.example.com/path"
        rows = app.runs(REPO, BRANCH, [run(11, "failure", html_url=fake, url=fake)])
        rows += app.jobs(REPO, 50000003111, 2, [job(html_url=fake, url=fake)], 1)
        self.assertNotIn("unrelated.example.com", text(rows))
        for row in rows:
            for field in ("url", "open_url"):
                if row.get(field):
                    link = urlsplit(row[field])
                    self.assertEqual((link.scheme, link.netloc), ("https", "github.com"))
                    self.assertTrue(link.path.startswith("/acme/widgets/"))


class JobRows(unittest.TestCase):
    def test_failed_step_is_visible(self):
        rows = app.jobs(REPO, 50000003111, 2, [job()], 1)
        self.assertIn("Verify exports", text(rows))

    def test_failed_job_without_step_data_does_not_disappear(self):
        rows = app.jobs(REPO, 50000003111, 2, [job(steps=[])], 1)
        self.assertIn("Linux", text(rows))
        self.assertRegex(text(rows), r"(?i)fail")

    def test_partial_page_discloses_more_jobs(self):
        rows = app.jobs(REPO, 50000003111, 2, [job()], 127)
        self.assertIn("Verify exports", text(rows))
        self.assertIn("127", text(rows))

    def test_no_jobs_is_not_reported_as_a_successful_run(self):
        rows = app.jobs(REPO, 50000003111, 2, [], 0)
        self.assertTrue(rows)
        self.assertRegex(text(rows), r"(?i)jobs?")
        self.assertNotRegex(text(rows), r"(?i)\b(passed|recovered|all clear)\b")


if __name__ == "__main__":
    unittest.main()
