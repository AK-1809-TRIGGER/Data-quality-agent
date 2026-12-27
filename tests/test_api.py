import importlib.util
import json
import pathlib
import unittest

HAS_API = all(importlib.util.find_spec(name) is not None for name in ("fastapi", "httpx", "multipart"))
ROOT = pathlib.Path(__file__).resolve().parents[1]


@unittest.skipUnless(HAS_API, "Install requirements-api.txt for API contract tests")
class ApiTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from dq_agent.api import app
        self.client = TestClient(app)

    def test_health_and_analyze(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        homepage = self.client.get("/")
        self.assertEqual(homepage.status_code, 200)
        self.assertIn("Run data-quality audit", homepage.text)
        fixture = (ROOT / "fixtures/orders.csv").read_bytes()
        schema = (ROOT / "fixtures/orders.schema.json").read_text()
        response = self.client.post("/analyze", files={"csv_file": ("orders.csv", fixture, "text/csv")},
                                    data={"contract_json": schema})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["evidence"]["check_duplicates"]["exact_duplicate_count"], 1)

    def test_malformed_api_input(self):
        response = self.client.post("/analyze", files={"csv_file": ("bad.csv", b"a,b\n1\n", "text/csv")})
        self.assertEqual(response.status_code, 422)

    def test_rejects_oversized_request(self):
        from dq_agent.api import MAX_REQUEST_BYTES
        response = self.client.post("/analyze", files={"csv_file": ("large.csv", b"x" * (MAX_REQUEST_BYTES + 1))})
        self.assertEqual(response.status_code, 413)
