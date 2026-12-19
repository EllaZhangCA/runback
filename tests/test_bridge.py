"""End-to-end row checks. Network responses here are synthetic, never used for the demo."""
import unittest
from unittest.mock import patch
from test_runs import app, run, job, REPO, BRANCH, text


class Bridge(unittest.TestCase):
    def test_select_then_drill(self):
        with patch.object(app, "get", side_effect=AssertionError("unexpected network")):
            start = app.resolve([REPO])[0]
            workflow = app.resolve(list(start["nav"].values()), True)[0]
            found = app.resolve(list(workflow["nav"].values()), True)[0]
        self.assertEqual(workflow["title"], "Package")
        self.assertIn("Verify exports", found["copy_text"])
        self.assertIn("/runs/71/job/2", found["copy_text"])

    def test_repo_names_cannot_change_hosts(self):
        with patch.object(app, "get", side_effect=AssertionError("no network")):
            for x in ["acme/..", "a/b/c", "https://example.com", "u@foo/bar", "a/-/b",
                      "a/%2e", "a/../b", "a\\b", "a/b?key=99", "a/b#1", "ß/b", "a/"+"x"*70]:
                self.assertNotIn("nav", app.resolve([x])[0])
            for x in ["a._b/extra", "x._..", "abc%2f", "/owner/repo", "a._b?next=x"]:
                with self.assertRaises(ValueError):
                    app.resolve(["runs", x])

    def test_newer_tip_is_not_credited_with_earlier_success(self):
        rows = app.runs(REPO, BRANCH, [run(12, "success")], "f"*40)
        self.assertIn("Older", text(rows[0]))
        self.assertIn("No push runs on HEAD", rows[-2]["headline"])
        self.assertNotIn("0 failed", rows[-2]["copy_text"])

    def test_scope_and_sort(self):
        items = [run(2, "failure", event="pull_request", workflow=16),
                 run(1, "failure", head_branch="dev", workflow=17),
                 run(4, "failure", workflow=18), run(5, "success")]
        rows = app.runs(REPO, BRANCH, items, items[-1]["head_sha"])
        self.assertIn("Passed", rows[0]["headline"])
        self.assertIn("1 of 2 observed", rows[-2]["subtitle"])
        self.assertEqual(len(rows), 4)

    def test_rerun_is_one_observation(self):
        a = run(10, "success", run_attempt=2)
        rows = app.runs(REPO, BRANCH, [a, run(10, "failure")], a["head_sha"])
        self.assertIn("Passed", rows[0]["headline"])
        self.assertIn(".2.", rows[0]["nav"]["arg"])
        self.assertNotIn("Recovered", text(rows))

    def test_wrong_attempt_and_missing_total_fail(self):
        for total, record in [(None, job()), (1, job(run_attempt=3)), (0, job())]:
            with self.assertRaises(ValueError):
                app.jobs(REPO, 50000003111, 2, [record], total)

    def test_no_jobs_and_empty_runs(self):
        self.assertIn("No push runs", text(app.runs(REPO, BRANCH, [])))
        with self.assertRaises(ValueError):
            app.jobs(REPO, 731, 1, [], 2)

    def test_header_and_redirect_handling(self):
        for status in (301, 403, 404, 500):
            with patch.object(app.http.client, "HTTPSConnection") as conn:
                res = conn.return_value.getresponse.return_value
                res.status = status
                res.getheader.side_effect = {"X-RateLimit-Remaining": "0",
                                             "X-RateLimit-Reset": "1797653817"}.get
                with self.assertRaises(ValueError) as err:
                    app.get("/repos/acme/widgets")
                if status == 403:
                    self.assertIn("04:16:57 UTC", str(err.exception))
                conn.assert_called_once_with("api.github.com", timeout=5)
                call = conn.return_value.request
                self.assertEqual(call.call_count, 1)
                self.assertEqual(call.call_args.args[0], "GET")
                self.assertNotIn("Authorization", call.call_args.kwargs["headers"])

    def test_malformed_or_oversized_response(self):
        with patch.object(app.http.client, "HTTPSConnection") as conn:
            res = conn.return_value.getresponse.return_value
            res.status = 200
            for bad in (b"not json", b"[]", b"x"*4000001):
                res.read.return_value = bad
                with self.assertRaises(ValueError):
                    app.get("/repos/acme/widgets")

    def test_inputs_and_api_fields(self):
        sha = "a"*40
        fake = run(111, "success", head_branch="test/tmp+x", head_sha=sha)
        with patch.object(app, "get", side_effect=[{"default_branch": "test/tmp+x"},
                                    {"workflow_runs": [fake]}, [{"sha": sha}]]) as read:
            rows = app.resolve(["runs", "acme._widgets"])
            self.assertIn("test%2Ftmp%2Bx", read.call_args_list[1].args[0])
            self.assertIn("HEAD", rows[0]["subtitle"])
            self.assertEqual(read.call_count, 3)
        self.assertEqual(app.kit.validate_rows(rows), [])

    def test_opaque_api_name(self):
        for name in ["user@example.com", "https://example.com", "a"*80]:
            self.assertNotIn(name, text(app.runs(REPO, BRANCH, [run(10, "failure", name)])))

    def test_application_file_is_current(self):
        manifest = app.HERE.parent / "runback" / "utilities" / "runback.yaml"
        self.assertEqual(manifest.read_text(encoding="utf-8"), app.emit_yaml())
        self.assertFalse(app.CFG["api"]["fixture_default"])

    def test_handoff_targets_match_fixed_host(self):
        self.assertIn('url_template: "https://github.com/{{row.github_path}}"', app.emit_yaml())
        rows = app.resolve(["runs", "acme._widgets"], True) + app.resolve(["jobs", "71.1.acme._widgets"], True)
        for row in rows:
            if row.get("open_url"):
                self.assertEqual("https://github.com/" + row["github_path"], row["open_url"])
                if "nav" not in row:
                    self.assertIn(row["open_url"], row["copy_text"])
                else:
                    self.assertFalse(row.get("copy_text"))


if __name__ == "__main__":
    unittest.main()
