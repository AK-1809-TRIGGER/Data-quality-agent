"""Reject ambiguous and malformed contracts at parser and HTTP boundaries."""
import importlib.util
import unittest

from dq_agent.data import InputError, parse_schema

BAD_SCHEMAS = {
    "duplicate_column": b'{"columns":{"x":{"type":"number"},"x":{"type":"string"}}}',
    "duplicate_rule": b'{"columns":{"x":{"type":"number","min":0,"min":1}}}',
    "duplicate_root": b'{"columns":{"x":{"type":"number"}},"columns":{"x":{"type":"string"}}}',
    "huge_integer": b'{"columns":{"x":{"type":"number","min":' + b'9'*5000 + b'}}}',
    "deep_nesting": b'{"columns":{"x":{"type":' + b'['*2000 + b'0' + b']'*2000 + b'}}}',
    "nan": b'{"columns":{"x":{"type":"number","min":NaN}}}',
    "infinity": b'{"columns":{"x":{"type":"number","max":Infinity}}}',
    "lone_surrogate": br'{"columns":{"\ud800":{"type":"number"}}}',
}


class StrictSchemaTests(unittest.TestCase):
    def test_malformed_schema_cases(self):
        for name, raw in BAD_SCHEMAS.items():
            with self.subTest(name=name):
                with self.assertRaises(InputError):
                    parse_schema(raw)

    def test_utf8_only(self):
        valid = '{"columns":{"x":{"type":"number"}}}'
        for encoding in ("utf-16", "utf-32"):
            with self.subTest(encoding=encoding):
                with self.assertRaises(InputError):
                    parse_schema(valid.encode(encoding))

    def test_valid_bom_and_unicode(self):
        self.assertEqual(parse_schema(b'\xef\xbb\xbf{"columns":{"x":{"type":"number"}}}'), {"x": {"type": "number"}})
        self.assertEqual(parse_schema(br'{"columns":{"\ud83d\ude00":{"type":"string"}}}'), {"😀": {"type": "string"}})


@unittest.skipUnless(all(importlib.util.find_spec(name) is not None for name in ("fastapi", "httpx", "multipart")), "API dependencies not installed")
class StrictSchemaApiTests(unittest.TestCase):
    def test_malformed_contract_http_422(self):
        from fastapi.testclient import TestClient
        from dq_agent.api import app
        client = TestClient(app, raise_server_exceptions=False)
        for name, raw in BAD_SCHEMAS.items():
            with self.subTest(name=name):
                response = client.post("/analyze", files={"csv_file": ("synthetic.csv", b"x\n1\n", "text/csv")},
                                       data={"contract_json": raw.decode("utf-8")})
                self.assertEqual(response.status_code, 422, response.text)
