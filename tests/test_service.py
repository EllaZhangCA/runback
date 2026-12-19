"""Exercise the real HTTP handler on an ephemeral loopback port."""
import http.client
import json
import os
import threading
import unittest
from unittest.mock import patch

import serve


class Service(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = serve.Server((serve.HOST, 0), serve.Handler)
        cls.worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join()

    def call(self, path="/runback?view=overview&arg=-&arg2=-", headers=None, method="GET"):
        conn = http.client.HTTPConnection(serve.HOST, self.server.server_port, timeout=4)
        try:
            conn.request(method, path, headers=headers if headers is not None else {"X-Runback": "boltex"})
            res = conn.getresponse()
            data = res.read()
            self.assertIsNone(res.getheader("Access-Control-Allow-Origin"))
            if res.status == 200:
                self.assertEqual(res.getheader("Cache-Control"), "no-store")
                return json.loads(data)["rows"]
            return res.status
        finally:
            conn.close()

    def test_choose_or_type(self):
        with patch.object(serve.app, "get", side_effect=AssertionError("unexpected network")):
            rows = self.call()
            self.assertEqual(len(rows), 2)
            typed = self.call("/runback?view=cli%2Fcli&arg=-&arg2=-")
            self.assertEqual(rows[1]["nav"], typed[0]["nav"])
            self.assertEqual(typed[0]["nav"]["arg"], "cli._cli")

    def test_reject_browser_and_other_hosts(self):
        for k in ("Origin", "Sec-Fetch-Site", "Referer", "Host"):
            self.assertEqual(self.call(headers={"X-Runback": "boltex", k: "example.com"}), 403)
        self.assertEqual(self.call(headers={}), 403)
        self.assertEqual(self.call(method="POST"), 501)

    def test_bad_request(self):
        for path in ("/", "/runback?view=x&arg=-&arg2=-&p=1", "/runback?view=x&view=y&arg=-",
                     "/runback?view=%0A&arg=-&arg2=-", "/runback?view=x&arg=1", "/runback?view=" + "z"*900):
            self.assertEqual(self.call(path), 400)

    def test_api_error_does_not_expose_paths(self):
        with patch.object(serve.app, "get", side_effect=OSError("local trace")):
            rows = self.call("/runback?view=runs&arg=cli._cli&arg2=-")
        self.assertEqual(rows[0]["title"], "GitHub unavailable")
        self.assertNotIn("local trace", str(rows))

    def test_overview_cannot_preview_the_wrong_workflow(self):
        rows = serve.present(serve.app.resolve(["runs", "acme._widgets"], True))
        self.assertGreater(len(rows), 1)
        self.assertEqual(len(set(r["body"] for r in rows)), 1)
        self.assertIn("Package", rows[0]["body"])
        self.assertEqual(len(set(r["nav"]["arg"] for r in rows)), len(rows))

    def test_links_follow_the_named_failed_job(self):
        rows = serve.present(serve.app.resolve(["jobs", "71.1.p68.1.acme._widgets"], True))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Wheel")
        self.assertIn("Lint", rows[0]["body"])
        self.assertIn("/job/2", rows[0]["open_url"])
        self.assertIn("/job/3", rows[0]["copy_text"])
        self.assertEqual(serve.app.kit.validate_rows(rows, manifest_actions=2), [])

    def test_fixture_environment_ignored_on_server(self):
        with patch.dict(os.environ, {"BOLT_APP_FIXTURE": "1"}), patch.object(
                serve.app, "get", side_effect=[{"default_branch": "main"}, {"workflow_runs": []},
                                               [{"sha": "a"*40}]]) as get:
            rows = self.call("/runback?view=runs&arg=acme._widgets&arg2=-")
            self.assertEqual(get.call_count, 3)
            self.assertEqual(rows[0]["title"], "No push runs found")

    def test_bad_job_and_private_url(self):
        with patch.object(serve.app, "get", side_effect=AssertionError("unexpected network")):
            rows = self.call("/runback?view=jobs&arg=1.1.example._..&arg2=-")
            self.assertEqual(rows[0]["title"], "Cannot read this selection")
            rows = self.call("/runback?view=https%3A%2F%2Fexample.com&arg=-&arg2=-")
            self.assertIn("No request", rows[0]["subtitle"])


if __name__ == "__main__":
    unittest.main()
