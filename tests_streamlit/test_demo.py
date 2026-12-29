"""Run via python -m unittest discover -s tests_streamlit -v."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from dq_agent.data import InputError
from streamlit_app import DEMO_MAX_BYTES, audit

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "streamlit_app.py"


class StreamlitDemoTests(unittest.TestCase):
    def test_sample_metrics(self):
        app = AppTest.from_file(str(APP)).run(timeout=30)
        self.assertFalse(app.exception)
        self.assertEqual([(m.label, m.value) for m in app.metric], [
            ("Peak process RSS", "29,720 KiB"), ("Invalid cells counted", "499,500"),
            ("Automated tests passed", "29 / 29"),
            ("Data rows", "16"), ("Columns", "5"), ("Missing fields", "1"),
            ("Extra exact duplicates", "1"), ("Schema flags", "4"),
            ("Numeric review flags", "3"),
        ])
        self.assertEqual(len(app.dataframe), 6)
        self.assertIn("Human review recommended", app.warning[0].value)
        self.assertEqual(app.metric[0].delta, "-60.6% vs before")
        documentation = "\n".join(m.value for m in app.markdown)
        self.assertIn("75,456 → 29,720 KiB", documentation)
        self.assertIn("all six reports had identical SHA-256 hashes", documentation)
        self.assertIn("999,190-byte synthetic fixture", documentation)
        self.assertIn("PERFORMANCE.md", documentation)
        self.assertTrue(any("not hosted latency" in c.value for c in app.caption))
        self.assertIn("Real-world problem → solution", documentation)
        self.assertIn("**What this project solves**", documentation)
        self.assertIn("before a Power BI refresh or ETL import", documentation)
        self.assertIn("16 synthetic order records", documentation)
        for source_path in ("dq_agent/tools.py", "fixtures/orders.csv", "fixtures/orders.schema.json", "examples/fixture_report.json"):
            self.assertIn(source_path, documentation)
        self.assertTrue(any("not a deployed Power BI integration" in c.value for c in app.caption))
        self.assertLess(documentation.index("Real-world problem → solution"), documentation.index("Performance benchmark"))

    def test_upload_requires_consent_and_renders_non_sensitive_fixture(self):
        app = AppTest.from_file(str(APP)).run(timeout=30)
        app.radio[0].set_value("Upload a non-sensitive CSV").run()
        self.assertTrue(app.button[0].disabled)
        sample = b"name,amount\nraw-example-only,7\nraw-example-only,7\nother-example,\n"
        app.file_uploader[0].set_value(("synthetic.csv", sample, "text/csv")).run()
        self.assertTrue(app.button[0].disabled)
        app.checkbox[0].set_value(True).run()
        self.assertFalse(app.button[0].disabled)
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertEqual([(m.label, m.value) for m in app.metric], [
            ("Peak process RSS", "29,720 KiB"), ("Invalid cells counted", "499,500"),
            ("Automated tests passed", "29 / 29"),
            ("Data rows", "3"), ("Columns", "2"), ("Missing fields", "1"),
            ("Extra exact duplicates", "1"), ("Schema flags", "Not checked"),
            ("Numeric review flags", "0"),
        ])
        report_text = "\n".join(str(frame.value) for frame in app.dataframe)
        self.assertNotIn("raw-example-only", report_text)

    def test_contract_and_no_external_network(self):
        csv = (ROOT / "fixtures" / "orders.csv").read_bytes()
        schema = (ROOT / "fixtures" / "orders.schema.json").read_bytes()
        with patch("dq_agent.agent.urllib.request.urlopen", side_effect=AssertionError("Network prohibited")):
            result = audit(csv, schema)
        self.assertTrue(result["read_only"])
        self.assertEqual(result["planner"], "local")
        self.assertEqual(len(result["tool_trace"]), 4)
        self.assertEqual(result["evidence"]["check_schema"]["issue_count"], 4)
        json.dumps(result, allow_nan=False)

    def test_public_demo_limits_and_invalid_input(self):
        with self.assertRaisesRegex(InputError, "1 MB"):
            audit(b"x" * (DEMO_MAX_BYTES + 1))
        with self.assertRaisesRegex(InputError, "20,000 rows"):
            audit(b"col\n" + b"v\n" * 20_001)
        with self.assertRaisesRegex(InputError, "50 columns"):
            audit((",".join(f"c{i}" for i in range(51)) + "\n").encode())
        with self.assertRaises(InputError):
            audit(b"a,b\n1\n")
        with self.assertRaises(InputError):
            audit(b"a\n1\n", b"{invalid schema}")


if __name__ == "__main__":
    unittest.main()
