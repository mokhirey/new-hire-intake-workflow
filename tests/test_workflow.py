from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "simulator"))

from workflow import (  # noqa: E402
    load_workflow,
    read_submissions,
    run_one,
    validate_workflow,
    write_outputs,
)


class WorkflowJsonTests(unittest.TestCase):
    def test_json_is_structurally_importable(self):
        workflow = load_workflow()
        errors = validate_workflow(workflow)
        self.assertEqual(errors, [])
        types = {n["type"] for n in workflow["nodes"]}
        self.assertIn("n8n-nodes-base.webhook", types)
        self.assertIn("n8n-nodes-base.httpRequest", types)
        self.assertIn("n8n-nodes-base.emailSend", types)
        self.assertIn("n8n-nodes-base.slack", types)
        self.assertTrue(any("fake-cedar.example" in n["parameters"].get("url", "") for n in workflow["nodes"] if n["type"].endswith("httpRequest")))

    def test_credentials_are_placeholders(self):
        workflow = load_workflow()
        cred_ids = []
        for node in workflow["nodes"]:
            for meta in (node.get("credentials") or {}).values():
                cred_ids.append(str(meta.get("id", "")))
        self.assertTrue(cred_ids)
        self.assertTrue(all("PLACEHOLDER" in i for i in cred_ids))


class SimulatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = {r["submission_id"]: r for r in read_submissions(ROOT / "data" / "fake_intake_submissions.csv")}
        cls.as_of = date(2026, 1, 5)

    def test_happy_path_creates_hris_it_laptop_email_slack(self):
        run = run_one(self.rows["SUB-01"], self.as_of)
        self.assertTrue(run["ok"])
        kinds = [a["kind"] for a in run["artifacts"]]
        self.assertEqual(kinds, ["hris_request", "it_ticket", "device_ticket", "welcome_email", "slack"])
        self.assertTrue(all(a["sent"] is False for a in run["artifacts"]))

    def test_no_laptop_skips_device_ticket(self):
        run = run_one(self.rows["SUB-05"], self.as_of)
        self.assertTrue(run["ok"])
        kinds = [a["kind"] for a in run["artifacts"]]
        self.assertNotIn("device_ticket", kinds)
        self.assertIn("it_ticket", kinds)

    def test_missing_email_fails_validation(self):
        run = run_one(self.rows["SUB-04"], self.as_of)
        self.assertFalse(run["ok"])
        self.assertEqual(run["reason"], "validation_failed")
        self.assertEqual(run["artifacts"][0]["kind"], "ops_email")

    def test_hris_failure_stops_before_it_ticket(self):
        run = run_one(self.rows["SUB-06"], self.as_of)
        self.assertFalse(run["ok"])
        self.assertEqual(run["reason"], "hris_failed")
        kinds = [a["kind"] for a in run["artifacts"]]
        self.assertEqual(kinds, ["hris_request", "ops_email"])

    def test_write_outputs(self):
        runs = [run_one(r, self.as_of) for r in self.rows.values()]
        with tempfile.TemporaryDirectory() as tmp:
            out = write_outputs(runs, Path(tmp))
            report = (out / "simulation_report.md").read_text(encoding="utf-8")
            self.assertIn("validation_failed", report)
            self.assertIn("hris_failed", report)
            self.assertIn("Priya Shah", report)


if __name__ == "__main__":
    unittest.main()
