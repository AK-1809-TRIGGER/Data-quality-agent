"""A bounded planner, allowlisted read-only tools and evidence-based reports."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Callable

from .data import Dataset
from .tools import check_duplicates, check_outliers, check_schema, profile_columns

TOOL_DESCRIPTIONS = {
    "profile_columns": "Summarize nulls, inferred types and unique nonblank values.",
    "check_duplicates": "Find exact duplicate records across all CSV fields.",
    "check_schema": "Compare data with the optional explicit validation contract.",
    "check_outliers": "Flag unusual numeric values using robust MAD or outer IQR fences.",
}
ALL_TOOLS = tuple(TOOL_DESCRIPTIONS)
MAX_MODEL_CALLS = 1
MAX_PROPOSED_TOOLS = len(ALL_TOOLS)


def local_planner(_: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"name": name, "arguments": {}} for name in ALL_TOOLS]


def safe_planner_context(ds: Dataset, schema: dict[str, Any] | None) -> dict[str, Any]:
    """Pseudonyms and coarse aggregate metadata only; never row data or headers."""
    return {
        "rows": len(ds.rows),
        "columns": [{
            "id": f"c{i}",
            "has_contract": name in (schema or {}),
            "expected_type": (schema or {}).get(name, {}).get("type"),
        } for i, name in enumerate(ds.columns)],
        "has_schema": schema is not None,
    }


def make_openai_planner(model: str) -> Callable[[dict[str, Any]], list[dict[str, Any]]]:
    """Explicit opt-in; one API request to choose tools, no tool results/rows sent."""
    if not model or not model.strip():
        raise ValueError("Supply an explicit OpenAI model with --model.")
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise ValueError("Set OPENAI_API_KEY before using the optional planner.")

    def planner(context: dict[str, Any]) -> list[dict[str, Any]]:
        request_data = {
            "model": model,
            "messages": [
                {"role": "system", "content": (
                    "Choose up to four read-only tools for a CSV quality report. "
                    "Only choose the listed functions, with empty argument objects. "
                    "The application will run them locally and build the report itself. "
                    "Do not request actions, row values, headers, or transformations."
                )},
                {"role": "user", "content": json.dumps(context)},
            ],
            "tools": [{"type": "function", "function": {
                "name": name,
                "description": description,
                "strict": True,
                "parameters": {"type": "object", "properties": {}, "required": [],
                               "additionalProperties": False},
            }} for name, description in TOOL_DESCRIPTIONS.items()],
            "tool_choice": "auto",
        }
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=json.dumps(request_data).encode("utf-8"),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as response:
                # Bound the response; log neither the credential nor remote error body.
                raw = response.read(1_000_001)
            if len(raw) > 1_000_000:
                raise ValueError("Planner response too large")
            response_obj = json.loads(raw)
            calls = response_obj["choices"][0]["message"].get("tool_calls", [])
            if not isinstance(calls, list):
                raise ValueError("Invalid planner result")
            results = []
            for call in calls[:MAX_PROPOSED_TOOLS]:
                function = call.get("function", {}) if isinstance(call, dict) else {}
                try:
                    args = json.loads(function.get("arguments", "{}"))
                except (json.JSONDecodeError, TypeError):
                    args = None
                results.append({"name": function.get("name"), "arguments": args})
            return results
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise RuntimeError("Optional API planner failed; local planner used.") from None

    return planner


def recommendations(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    actions = []

    def add(category: str, message: str, **details):
        actions.append({"category": category, "action": message, "requires_human_review": True, **details})

    for column in evidence["profile_columns"]["columns"]:
        if column["missing_count"]:
            add("missing", "Investigate the source of missing values; agree on a valid replacement or exclusion policy.",
                column=column["column"], count=column["missing_count"])
    dup = evidence["check_duplicates"]
    if dup["exact_duplicate_count"]:
        add("duplicates", "Review repeated events against business identifiers before deciding whether to deduplicate.",
            count=dup["exact_duplicate_count"])
    contract = evidence["check_schema"]
    if contract["missing_columns"]:
        add("schema", "Confirm the source export contains all expected columns.", columns=contract["missing_columns"])
    if contract["extra_columns"]:
        add("schema", "Check whether extra columns reflect schema drift or approved business additions.", columns=contract["extra_columns"])
    for violation in contract["violations"]:
        add("schema", "Inspect affected source records and confirm the correct value or contract before remediation.",
            column=violation["column"], reason=violation["reason"], count=violation["count"])
    for col in evidence["check_outliers"]["columns"]:
        if col["flag_count"]:
            add("outliers", "Investigate unusual numeric values in business context; do not automatically drop or cap them.",
                column=col["column"], count=col["flag_count"])
    return actions


def analyze(ds: Dataset, schema: dict[str, Any] | None = None,
            planner: Callable | None = None, planner_name: str = "local") -> dict[str, Any]:
    """Only four named read-only tools, one proposed plan, fixed coverage fallback."""
    evidence: dict[str, Any] = {}
    trace = []
    tools = {
        "profile_columns": lambda: profile_columns(ds),
        "check_duplicates": lambda: check_duplicates(ds),
        "check_schema": lambda: check_schema(ds, schema),
        "check_outliers": lambda: check_outliers(ds, schema),
    }

    def execute(proposal: Any, origin: str):
        if not isinstance(proposal, dict):
            trace.append({"tool": "unknown", "origin": origin, "status": "rejected", "reason": "bad_call"})
            return
        name = proposal.get("name")
        args = proposal.get("arguments")
        if not isinstance(name, str) or name not in tools:
            # Do not echo arbitrary model text or arguments into the result.
            trace.append({"tool": "unknown", "origin": origin, "status": "rejected", "reason": "not_allowlisted"})
            return
        if type(args) is not dict or args:
            trace.append({"tool": name, "origin": origin, "status": "rejected", "reason": "invalid_arguments"})
            return
        if name in evidence:
            trace.append({"tool": name, "origin": origin, "status": "skipped", "reason": "duplicate_call"})
            return
        evidence[name] = tools[name]()
        trace.append({"tool": name, "origin": origin, "status": "ok"})

    context = safe_planner_context(ds, schema)
    try:
        proposed = (planner or local_planner)(context)
    except RuntimeError:
        proposed = []
        trace.append({"tool": "planner", "origin": planner_name, "status": "fallback", "reason": "planner_failure"})
    if not isinstance(proposed, list):
        proposed = []
        trace.append({"tool": "planner", "origin": planner_name, "status": "fallback", "reason": "invalid_plan"})
    for proposal in proposed[:MAX_PROPOSED_TOOLS]:
        execute(proposal, planner_name)
    for name in ALL_TOOLS:
        if name not in evidence:
            execute({"name": name, "arguments": {}}, "coverage_fallback")

    actions = recommendations(evidence)
    return {
        "report_version": "1.0",
        "planner": planner_name,
        "read_only": True,
        "row_numbering": "1-based data rows after header; multiline quoted fields count as one record",
        "evidence": evidence,
        "review_required": bool(actions),
        "recommendations": actions,
        "tool_trace": trace,
        "limitations": [
            "Blank or whitespace-only fields are missing; the literal strings NA, NULL and N/A are retained.",
            "Missing values, schema problems, duplicates and numeric flags can overlap; counts are not unique affected rows.",
            "Without an explicit schema, inferred types are descriptive rather than enforceable.",
            "No row values are emitted. The optional API planner receives row/column counts and pseudonymized column contract types, not raw headers or rows.",
            "No changes to source data are proposed as automatic actions.",
        ],
    }
