import json
import pathlib
import subprocess
import sys
import unittest
from unittest.mock import patch

from dq_agent.agent import analyze, safe_planner_context, make_openai_planner
from dq_agent.data import InputError, MAX_BYTES, parse_csv, parse_schema, read_csv, read_schema

ROOT = pathlib.Path(__file__).resolve().parents[1]
CSV = ROOT / "fixtures/orders.csv"
SCHEMA = ROOT / "fixtures/orders.schema.json"


class DataQualityTests(unittest.TestCase):
    def setUp(self):
        self.ds = read_csv(CSV)
        self.schema = read_schema(SCHEMA)

    def test_deterministic_fixture_evidence(self):
        report = analyze(self.ds, self.schema)
        self.assertEqual(report, analyze(self.ds, self.schema))
        self.assertTrue(report["review_required"])
        self.assertTrue(report["read_only"])
        evidence = report["evidence"]
        profile = evidence["profile_columns"]
        self.assertEqual(profile["row_count"], 16)
        self.assertEqual(profile["column_count"], 5)
        self.assertEqual(profile["columns"][-1]["missing_count"], 1)
        self.assertEqual(profile["columns"][-1]["missing_example_rows"], [12])
        self.assertEqual(evidence["check_duplicates"]["exact_duplicate_count"], 1)
        self.assertEqual(evidence["check_duplicates"]["examples"], [{"row": 11, "first_row": 10}])
        grouped = {(v["column"], v["reason"]): v["count"] for v in evidence["check_schema"]["violations"]}
        self.assertEqual(grouped, {
            ("order_date", "invalid_type"): 1,
            ("quantity", "invalid_type"): 1,
            ("quantity", "below_minimum"): 1,
            ("segment", "required_missing"): 1,
        })
        amounts = next(c for c in evidence["check_outliers"]["columns"] if c["column"] == "amount")
        self.assertEqual(amounts["method"], "modified_z_mad")
        self.assertEqual(amounts["flag_example_rows"], [16])
        self.assertEqual(len(report["tool_trace"]), 4)
        self.assertTrue(all(r["requires_human_review"] for r in report["recommendations"]))

    def test_no_schema_not_a_violation(self):
        result = analyze(parse_csv(b"x\n1\nbanana\n"), None)
        self.assertEqual(result["evidence"]["check_schema"]["status"], "not_configured")
        self.assertEqual(result["evidence"]["check_schema"]["issue_count"], 0)
        self.assertFalse(result["review_required"])

    def test_no_flags_on_clean_csv(self):
        result = analyze(parse_csv(b"id,amount\nA,1\nB,2\n"))
        self.assertFalse(result["review_required"])

    def test_bad_shape_and_headers(self):
        for raw in [b"a,a\n1,2\n", b"a,b\n1\n", b",b\n1,2\n", b"", b"a\n\"unterminated"]:
            with self.subTest(raw=raw):
                with self.assertRaises(InputError):
                    parse_csv(raw)

    def test_size_and_encoding(self):
        with self.assertRaises(InputError):
            parse_csv(b"x" * (MAX_BYTES + 1))
        with self.assertRaises(InputError):
            parse_csv(b"x\n\xff")
        self.assertEqual(parse_csv(b"\xef\xbb\xbfa\n1\n").columns, ("a",))

    def test_blank_only_and_exact_duplicates(self):
        ds = parse_csv(b"id,label\n1,NA\n1,NA\n1, NA\n2, \n")
        report = analyze(ds)
        self.assertEqual(report["evidence"]["profile_columns"]["columns"][1]["missing_count"], 1)
        self.assertEqual(report["evidence"]["check_duplicates"]["exact_duplicate_count"], 1)

    def test_schema_missing_and_extra_columns(self):
        ds = parse_csv(b"actual\n1\n")
        report = analyze(ds, {"expected": {"type": "integer", "required": True}})
        ev = report["evidence"]["check_schema"]
        self.assertEqual(ev["missing_columns"], ["expected"])
        self.assertEqual(ev["extra_columns"], ["actual"])

    def test_schema_validation(self):
        for blob in [b"{}", b'{"columns":{"x":{"type":"float"}}}',
                     b'{"columns":{"x":{"type":"string","min":1}}}',
                     b'{"columns":{"x":{"type":"number","min":2,"max":1}}}',
                     b'{"columns":{"x":{"type":"boolean","required":"true"}}}']:
            with self.subTest(blob=blob):
                with self.assertRaises(InputError):
                    parse_schema(blob)

    def test_tool_allowlist_and_missing_coverage_fallback(self):
        def malicious(_):
            return [
                {"name": "write_file", "arguments": {"path": "/tmp/example"}},
                {"name": "profile_columns", "arguments": {"path": "unexpected"}},
                {"name": "check_duplicates", "arguments": {}},
                {"name": "check_duplicates", "arguments": {}},
                {"name": "delete_file", "arguments": {}},
            ]
        out = analyze(self.ds, self.schema, malicious, "test")
        self.assertEqual(set(out["evidence"]), {"profile_columns", "check_duplicates", "check_schema", "check_outliers"})
        self.assertEqual([t["status"] for t in out["tool_trace"][:4]], ["rejected", "rejected", "ok", "skipped"])
        self.assertNotIn("/tmp/example", json.dumps(out))

    def test_optional_planner_context_redaction(self):
        ds = parse_csv(b"SECRET_HEADER,another\nsecret-row-value,2\n")
        seen = []
        def planner(context):
            seen.append(context)
            return []
        report = analyze(ds, None, planner, "test")
        payload = json.dumps(seen)
        self.assertNotIn("SECRET_HEADER", payload)
        self.assertNotIn("secret-row-value", payload)
        self.assertIn("c0", payload)
        self.assertNotIn("secret-row-value", json.dumps(report))

    def test_api_planner_failure_coverage(self):
        def failed(_):
            raise RuntimeError("don't expose key")
        report = analyze(self.ds, self.schema, failed, "openai")
        self.assertEqual(report["tool_trace"][0]["status"], "fallback")
        self.assertNotIn("expose key", json.dumps(report))
        self.assertEqual(len(report["evidence"]), 4)

    def test_openai_planner_mocked_single_request(self):
        from io import BytesIO
        returned = {"choices": [{"message": {"tool_calls": [
            {"function": {"name": "check_duplicates", "arguments": "{}"}}
        ]}}]}
        class FakeResponse(BytesIO):
            pass
        with patch.dict("os.environ", {"OPENAI_API_KEY": "dummy-key"}):
            with patch("urllib.request.urlopen", return_value=FakeResponse(json.dumps(returned).encode())) as call:
                planner = make_openai_planner("test-model")
                result = analyze(self.ds, self.schema, planner, "openai")
                self.assertEqual(call.call_count, 1)
                request = call.call_args[0][0]
                self.assertEqual(request.full_url, "https://api.openai.com/v1/chat/completions")
                request_obj = json.loads(request.data)
                context = request_obj["messages"][1]["content"]
                self.assertNotIn("order_id", context)
                self.assertNotIn("ORD-001", context)
                self.assertEqual(result["tool_trace"][0]["tool"], "check_duplicates")
                self.assertEqual(len(result["evidence"]), 4)

    def test_outlier_insufficient_variation(self):
        ds = parse_csv(b"x\n1\n1\n1\n1\n1\n1\n1\n1\n")
        assert analyze(ds)["evidence"]["check_outliers"]["columns"][0]["status"] == "insufficient_variation"

    def test_nonfinite_and_extreme_numbers(self):
        ds = parse_csv(b"x\n1e308\n1e308\n1e308\n1e308\n1e308\n1e308\n1e308\n1e308\n-1e308\nNaN\n")
        schema = {"x": {"type": "number"}}
        result = analyze(ds, schema)
        self.assertEqual(result["evidence"]["check_schema"]["violations"][0]["count"], 1)
        json.dumps(result, allow_nan=False)

    def test_cli_entrypoint_readonly(self):
        before = CSV.read_bytes()
        proc = subprocess.run([sys.executable, "-m", "dq_agent", str(CSV), "--schema", str(SCHEMA), "--fail-on-issues"],
                              cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)
        self.assertTrue(json.loads(proc.stdout)["review_required"])
        self.assertEqual(before, CSV.read_bytes())

    def test_empty_data(self):
        report = analyze(parse_csv(b"id,amount\n"))
        self.assertEqual(report["evidence"]["profile_columns"]["row_count"], 0)


if __name__ == "__main__":
    unittest.main()
