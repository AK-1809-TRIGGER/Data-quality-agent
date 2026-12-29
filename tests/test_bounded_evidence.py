"""Preserve exact counts while limiting example rows on dirty inputs."""
import unittest
from dq_agent.data import parse_csv
from dq_agent.tools import check_duplicates, check_schema

class BoundedEvidenceTests(unittest.TestCase):
    def test_count_all_issues_keep_first_ten_examples(self):
        raw = b"a,b,c\n" + b"0,word,1\n"*20 + b"5,2,1\n"*15 + b"11,2,1\n"*15 + b",2,1\n"*15
        ds = parse_csv(raw)
        schema = {
            "a": {"type": "integer", "required": True, "min": 1, "max": 10},
            "b": {"type": "integer"}, "missing": {"type": "string"},
        }
        dup = check_duplicates(ds)
        self.assertEqual(dup["exact_duplicate_count"], 61)
        self.assertEqual(dup["duplicate_rate"], round(61/65, 6))
        self.assertEqual(dup["examples"], [{"row": i, "first_row": 1} for i in range(2, 12)])
        evidence = check_schema(ds, schema)
        self.assertEqual(evidence["issue_count"], 72)
        self.assertEqual(evidence["missing_columns"], ["missing"])
        self.assertEqual(evidence["extra_columns"], ["c"])
        self.assertEqual(evidence["violations"], [
            {"column": "a", "reason": "below_minimum", "count": 20, "example_rows": list(range(1,11))},
            {"column": "a", "reason": "above_maximum", "count": 15, "example_rows": list(range(36,46))},
            {"column": "a", "reason": "required_missing", "count": 15, "example_rows": list(range(51,61))},
            {"column": "b", "reason": "invalid_type", "count": 20, "example_rows": list(range(1,11))},
        ])

    def test_no_duplicate_or_schema_violations(self):
        ds = parse_csv(b"x\n1\n2\n")
        self.assertEqual(check_duplicates(ds)["examples"], [])
        self.assertEqual(check_schema(ds, {"x": {"type": "integer"}})["violations"], [])
