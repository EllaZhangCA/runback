"""A repeating red workflow is not proof of a repeating step."""
import unittest
from unittest.mock import patch

from test_runs import REPO, BRANCH, app, job, run


class StepEvidence(unittest.TestCase):
    def setUp(self):
        self.current = {"total_count": 1, "jobs": [job(run_id=71, run_attempt=1, head_sha="f"*40)]}
        self.older = {"total_count": 1, "jobs": [job(id=7, run_id=68, run_attempt=2, head_sha="a"*40)]}

    def read(self, older):
        with patch.object(app, "get", side_effect=[self.current, older]) as fetch:
            rows = app.resolve(["jobs", "71.1.p68.2.acme._widgets"])
            self.assertIn("/68/attempts/2/jobs?", fetch.call_args.args[0])
            self.assertEqual(app.kit.validate_rows(rows, manifest_actions=2), [])
            return rows[0]

    def test_same_step_needs_two_job_links(self):
        result = self.read(self.older)
        self.assertIn("Same first failed step on aaaaaaaa", result["body"])
        self.assertEqual(result["copy_text"].count("https://github.com/"), 2)
        self.assertIn("/runs/68/job/7", result["copy_text"])

    def test_different_step(self):
        self.older["jobs"][0]["steps"][1]["name"] = "Checkout dependencies"
        result = self.read(self.older)
        self.assertIn("Different step", result["body"])
        self.assertIn("Checkout dependencies", result["copy_text"])
        self.assertIn("Verify exports", result["headline"])

    def test_missing_evidence_never_masks_current_failure(self):
        for old in [OSError(), ValueError(), {}, {**self.older, "total_count": 200},
                    {"total_count": 2, "jobs": self.older["jobs"] * 2}]:
            row = self.read(old)
            self.assertIn("Verify exports", row["headline"])
            self.assertNotIn("Same first", row["body"])
            self.assertEqual(row["copy_text"].count("https://github.com/"), 1)

    def test_cancelled_never_used_as_previous_failure(self):
        observations = [run(11, "failure"), run(10, "cancelled"), run(9, "failure")]
        rows = app.runs(REPO, BRANCH, observations)
        self.assertNotIn(".p", rows[0]["nav"]["arg"])

    def test_job_labels_with_missing_history_are_not_matched(self):
        self.older["jobs"][0]["name"] = "Other job"
        self.assertNotIn("Same first failed step", self.read(self.older)["body"])

    def test_long_repository_still_drills_into_latest(self):
        rows = app.runs("org/" + "a"*41, BRANCH, [run(11, "failure"), run(10, "failure")])
        self.assertNotIn(".p", rows[0]["nav"]["arg"])
        self.assertLessEqual(len(rows[0]["nav"]["arg"]), 64)
