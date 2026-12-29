"""Read-only tools returning structured, aggregate evidence."""

from __future__ import annotations

import statistics as stats
from typing import Any

from .data import Dataset, infer_kind, is_null, numeric_value, parse_value

EXAMPLES_LIMIT = 10
MIN_OUTLIER_COUNT = 8


def profile_columns(ds: Dataset) -> dict[str, Any]:
    cols = []
    for i, name in enumerate(ds.columns):
        vals = list(ds.values(i))
        null_rows = [j for j, v in enumerate(vals, start=1) if is_null(v)]
        present = [v for v in vals if not is_null(v)]
        cols.append({
            "column": name,
            "column_id": f"c{i}",
            "inferred_type": infer_kind(vals),
            "missing_count": len(null_rows),
            "missing_rate": round(len(null_rows) / len(vals), 6) if vals else 0.0,
            "missing_example_rows": null_rows[:EXAMPLES_LIMIT],
            "unique_nonblank_count": len(set(present)),
            "numeric_parse_count": sum(numeric_value(v) is not None for v in present),
        })
    return {"row_count": len(ds.rows), "column_count": len(ds.columns), "columns": cols}


def check_duplicates(ds: Dataset) -> dict[str, Any]:
    first: dict[tuple[str, ...], int] = {}
    duplicate_count = 0
    duplicate_rows = []
    for i, row in enumerate(ds.rows, start=1):
        if row in first:
            duplicate_count += 1
            if len(duplicate_rows) < EXAMPLES_LIMIT:
                duplicate_rows.append({"row": i, "first_row": first[row]})
        else:
            first[row] = i
    return {
        "exact_duplicate_count": duplicate_count,
        "duplicate_rate": round(duplicate_count / len(ds.rows), 6) if ds.rows else 0.0,
        "examples": duplicate_rows,
        "method": "exact equality across all original string fields; first occurrence retained for reference",
    }


def check_schema(ds: Dataset, schema: dict[str, dict[str, Any]] | None) -> dict[str, Any]:
    if schema is None:
        return {
            "status": "not_configured",
            "issue_count": 0,
            "missing_columns": [],
            "extra_columns": [],
            "violations": [],
            "note": "Inferred types are observations, not requirements. Supply an explicit schema to check violations.",
        }
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    violation_count = 0
    missing_columns = [name for name in schema if name not in ds.columns]
    extra_columns = [name for name in ds.columns if name not in schema]
    for name, rule in schema.items():
        if name not in ds.columns:
            continue
        j = ds.columns.index(name)
        for row_num, val in enumerate(ds.values(j), start=1):
            reason = None
            if is_null(val):
                if rule.get("required", False):
                    reason = "required_missing"
            else:
                try:
                    parsed = parse_value(val, rule["type"])
                except (ValueError, OverflowError):
                    reason = "invalid_type"
                else:
                    if "min" in rule and parsed < rule["min"]:
                        reason = "below_minimum"
                    elif "max" in rule and parsed > rule["max"]:
                        reason = "above_maximum"
            if reason:
                violation_count += 1
                key = name, reason
                record = grouped.get(key)
                if record is None:
                    record = {"column": name, "reason": reason, "count": 0, "example_rows": []}
                    grouped[key] = record
                record["count"] += 1
                if len(record["example_rows"]) < EXAMPLES_LIMIT:
                    record["example_rows"].append(row_num)
    return {"status": "checked", "issue_count": violation_count + len(missing_columns) + len(extra_columns),
            "missing_columns": missing_columns, "extra_columns": extra_columns,
            "violations": list(grouped.values())}


def check_outliers(ds: Dataset, schema: dict[str, dict[str, Any]] | None) -> dict[str, Any]:
    cols = []
    for col, name in enumerate(ds.columns):
        rule = (schema or {}).get(name)
        if rule and rule["type"] not in {"integer", "number"}:
            continue
        vals = list(ds.values(col))
        if rule is None and infer_kind(vals) not in {"integer", "number"}:
            continue
        numeric = [(row, n) for row, v in enumerate(vals, 1) if (n := numeric_value(v)) is not None]
        nums = [n for _, n in numeric]
        result = {"column": name, "numeric_count": len(nums), "flag_count": 0,
                  "flag_example_rows": [], "method": None}
        if len(nums) < MIN_OUTLIER_COUNT:
            result["status"] = "insufficient_numeric_values"
        else:
            # All computations must remain finite even for extreme inputs.
            # Scale first (including centering) to protect against overflow.
            scale = max(abs(v) for v in nums) or 1.0
            scaled = [x / scale for x in nums]
            c = stats.median(scaled)
            m = stats.median(abs(x - c) for x in scaled)
            if m > 0:
                flags = [row for (row, _), x in zip(numeric, scaled)
                         if abs(0.67448975 * (x - c)) > 3.5 * m]
                result.update(method="modified_z_mad", threshold=3.5, status="checked")
            else:
                q1, _, q3 = stats.quantiles(scaled, n=4, method="inclusive")
                iqr = q3 - q1
                if iqr > 0:
                    flags = [row for (row, _), x in zip(numeric, scaled)
                             if x < q1 - 3 * iqr or x > q3 + 3 * iqr]
                    result.update(method="outer_iqr_fence", threshold=3.0, status="checked")
                else:
                    flags = []
                    result["status"] = "insufficient_variation"
            result["flag_count"] = len(flags)
            result["flag_example_rows"] = flags[:EXAMPLES_LIMIT]
            result["median"] = c * scale
        cols.append(result)
    return {"columns": cols, "note": "Outlier flags are review candidates. A rare value is not necessarily an error."}
