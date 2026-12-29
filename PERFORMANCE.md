# Performance and operating envelope

The data quality engine counts all exact duplicates and schema violations while retaining only the first ten example row indices. The result is deterministic and read-only. The optimization aggregates schema findings while scanning rather than retaining one Python tuple for every invalid cell. The duplicate lookup still stores one entry per unique row; source parsing is bounded in memory.

## Reproducible local stress check

```bash
python -m benchmarks.dirty_csv
python -m unittest discover -s tests -v
python -m unittest discover -s tests_streamlit -v
```

Dec 29, 2026 audit (Python 3.12, Linux): three alternating fresh processes before and after the evidence aggregation change, 999,190 bytes, 9,990 rows, 50 columns, 499,500 invalid cells and 9,989 extra duplicate rows. All six report hashes were identical (SHA-256 3ff55c1deede7660abbeb60d74c1cc1e720c4e3342a30ef052edc655f0bbeb31).

| Measure (median of 3 local runs) | Before | After |
|---|---:|---:|
| Process peak RSS (KiB) | 75,456 | 29,720 |
| Analyze time (seconds) | 2.7710 | 2.5981 |
| Schema flags | 499,500 | 499,500 |
| Extra duplicates | 9,989 | 9,989 |

Peak RSS decreased 60.6% in this deliberately dirty fixture. Time varied with the host workload; this is not a general latency guarantee. No concurrent load was run against public hosting. The original example report remains byte-identical. Regression tests cover malformed schemas and consistent capped evidence counts.

## Deployment scope

The hosted Streamlit demo is bounded, read-only and does not send CSV content to an LLM. Never upload personal or confidential CSV data to the public instance. Local core limits are 5 MB, 100,000 records and 200 columns; public demo limits are 1 MB, 20,000 records and 50 columns. A real organizational deployment should use private ingress, authenticated users, controlled concurrency, size/rate limits, monitoring, a retention policy and an empirically validated load-test budget. No production SLA or live AWS/GCP deployment is claimed.
