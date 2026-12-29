"""Reproducible local stress test of a near-public-limit synthetic CSV.

Run from repository root: python -m benchmarks.dirty_csv
Peak RSS is process-wide on Linux and differs by OS; run in a fresh process.
"""
import hashlib
import json
import resource
import sys
import time
from dq_agent.agent import analyze
from dq_agent.data import parse_csv

def main():
    columns = [f"c{i}" for i in range(50)]
    raw = (",".join(columns) + "\n").encode() + (b"x,"*49 + b"x\n")*9990
    assert len(raw) <= 1_000_000
    schema = {c: {"type": "integer"} for c in columns}
    ds = parse_csv(raw)
    start = time.perf_counter()
    report = analyze(ds, schema)
    seconds = time.perf_counter()-start
    assert report["evidence"]["check_schema"]["issue_count"] == 499_500
    assert report["evidence"]["check_duplicates"]["exact_duplicate_count"] == 9989
    print(json.dumps({
        "rows": 9990, "columns": 50, "bytes": len(raw), "schema_flags": 499500,
        "duplicate_rows": 9989, "analyze_seconds": round(seconds,4),
        "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss if sys.platform.startswith("linux") else None,
        "report_sha256": hashlib.sha256(json.dumps(report,sort_keys=True,allow_nan=False).encode()).hexdigest()
    }, sort_keys=True))

if __name__ == "__main__":
    main()
