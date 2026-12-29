"""Public Streamlit portfolio demo: no keys, model calls, or persistent uploads."""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from dq_agent.agent import analyze
from dq_agent.data import InputError, MAX_SCHEMA_BYTES, parse_csv, parse_schema

ROOT = Path(__file__).resolve().parent
SAMPLE_CSV = ROOT / "fixtures" / "orders.csv"
SAMPLE_SCHEMA = ROOT / "fixtures" / "orders.schema.json"
# More conservative limits than the reusable engine for a shared free host.
DEMO_MAX_BYTES = 1_000_000
DEMO_MAX_ROWS = 20_000
DEMO_MAX_COLUMNS = 50
REPO_URL = "https://github.com/AK-1809-TRIGGER/Data-quality-agent"


def render_business_case() -> None:
    """Explain why the demonstrated audit matters before showing its metrics."""
    st.markdown("### Real-world problem → solution")
    problem, solution, use_case = st.columns(3, border=True)
    with problem:
        st.markdown("**Problem**")
        st.write("Duplicate orders can inflate revenue; blank fields and invalid dates or quantities can distort reports.")
    with solution:
        st.markdown("**What this project solves**")
        st.write("Audits CSVs with four deterministic checks, exposes evidence and gives human-review recommendations without changing source data.")
    with use_case:
        st.markdown("**Real-world use case**")
        st.write("A reporting analyst could review an order export before a Power BI refresh or ETL import to investigate questionable records.")
    st.markdown(
        "**Verified sample result:** 16 synthetic order records → 1 blank field, 1 extra exact duplicate, "
        "4 schema flags and 3 numeric review flags. Counts can overlap."
    )
    st.caption("AI-assisted portfolio implementation; a potential reporting workflow, not a deployed Power BI integration or measured client impact.")
    st.markdown(
        f"[Audit code]({REPO_URL}/blob/main/dq_agent/tools.py) · "
        f"[Sample CSV]({REPO_URL}/blob/main/fixtures/orders.csv) · "
        f"[Validation contract]({REPO_URL}/blob/main/fixtures/orders.schema.json) · "
        f"[Example JSON report]({REPO_URL}/blob/main/examples/fixture_report.json)"
    )


def render_benchmark() -> None:
    """Display recorded local evidence, not a live-host benchmark or SLA."""
    with st.container(border=True):
        st.markdown("### Performance benchmark")
        st.caption("Recorded local stress check · Python 3.12 / Linux · 29 Dec 2026")
        memory, coverage, tests = st.columns(3)
        memory.metric("Peak process RSS", "29,720 KiB", "-60.6% vs before", delta_color="inverse",
                      delta_arrow="down", border=True, help="Median before: 75,456 KiB.")
        coverage.metric("Invalid cells counted", "499,500", border=True)
        tests.metric("Automated tests passed", "29 / 29", border=True)
        st.markdown(
            "**75,456 → 29,720 KiB** median peak process memory across three alternating "
            "before/after fresh-process runs; all six reports had identical SHA-256 hashes. "
            "The 999,190-byte synthetic fixture contained 9,990 rows × 50 columns."
        )
        st.caption(
            "Local measurements, not hosted latency or concurrent throughput. "
            "25 core/API tests + 4 UI tests. No production SLA or real-world accuracy claimed."
        )
        st.markdown(f"[Benchmark methodology and reproduction commands]({REPO_URL}/blob/main/PERFORMANCE.md)")


def audit(raw: bytes, schema_raw: bytes | None = None) -> dict:
    """Run the same read-only engine as the CLI, with public-demo limits."""
    if len(raw) > DEMO_MAX_BYTES:
        raise InputError("Public demo limit: CSV must be at most 1 MB.")
    dataset = parse_csv(raw)
    if len(dataset.rows) > DEMO_MAX_ROWS or len(dataset.columns) > DEMO_MAX_COLUMNS:
        raise InputError("Public demo limit: at most 20,000 rows and 50 columns.")
    if schema_raw and len(schema_raw) > MAX_SCHEMA_BYTES:
        raise InputError("Schema must be at most 100 KB.")
    schema = parse_schema(schema_raw) if schema_raw else None
    # No optional remote planner is passed, regardless of environment variables.
    return analyze(dataset, schema)


def render_report(report: dict) -> None:
    evidence = report["evidence"]
    profile = evidence["profile_columns"]
    duplicates = evidence["check_duplicates"]
    schema = evidence["check_schema"]
    outliers = evidence["check_outliers"]
    missing = sum(c["missing_count"] for c in profile["columns"])
    numeric_flags = sum(c["flag_count"] for c in outliers["columns"])

    st.subheader("Quality overview")
    first, second, third = st.columns(3)
    first.metric("Data rows", f"{profile['row_count']:,}", border=True)
    second.metric("Columns", profile["column_count"], border=True)
    third.metric("Missing fields", missing, border=True)
    first, second, third = st.columns(3)
    first.metric("Extra exact duplicates", duplicates["exact_duplicate_count"], border=True)
    second.metric("Schema flags", schema["issue_count"] if schema["status"] == "checked" else "Not checked", border=True)
    third.metric("Numeric review flags", numeric_flags, border=True)
    if report["review_required"]:
        st.warning("Human review recommended. The audit does not change or delete any rows.")
    else:
        st.success("No flags detected by the configured checks. This is not a guarantee of data accuracy.")
    st.caption("Counts may overlap. They are individual checks, not unique affected records or a quality score.")

    profile_tab, evidence_tab, actions_tab, trace_tab = st.tabs(
        ["Column profile", "Check evidence", "Review recommendations", "Execution trace"]
    )
    with profile_tab:
        st.caption("Observed types and missingness; report contains no raw row values.")
        records = [{
            "Column": c["column"],
            "Observed type": c["inferred_type"],
            "Missing": c["missing_count"],
            "Missing (%)": round(c["missing_rate"] * 100, 2),
            "Distinct nonblank": c["unique_nonblank_count"],
            "Numeric parsed": c["numeric_parse_count"],
            "Example missing data rows": ", ".join(map(str, c["missing_example_rows"])),
        } for c in profile["columns"]]
        st.dataframe(records, hide_index=True, width="stretch")

    with evidence_tab:
        st.markdown("**Exact duplicates**")
        st.caption(duplicates["method"])
        st.dataframe(duplicates["examples"], hide_index=True, width="stretch")
        st.markdown("**Validation contract**")
        if schema["status"] != "checked":
            st.info(schema["note"])
        else:
            if schema["missing_columns"]:
                st.text("Missing columns: " + ", ".join(schema["missing_columns"]))
            if schema["extra_columns"]:
                st.text("Extra columns: " + ", ".join(schema["extra_columns"]))
            violations = [{
                "Column": v["column"], "Reason": v["reason"], "Count": v["count"],
                "Example data rows": ", ".join(map(str, v["example_rows"]))
            } for v in schema["violations"]]
            st.dataframe(violations, hide_index=True, width="stretch")
        st.markdown("**Robust numeric review**")
        st.caption(outliers["note"])
        st.dataframe([{
            "Column": v["column"],
            "Numeric values": v["numeric_count"],
            "Flag count": v["flag_count"],
            "Status": v["status"],
            "Method": v["method"] or "—",
            "Example data rows": ", ".join(map(str, v["flag_example_rows"])),
        } for v in outliers["columns"]], hide_index=True, width="stretch")

    with actions_tab:
        st.caption("All actions require a human to investigate and approve follow-up. They are not automated fixes.")
        recommendations = [{
            "Category": r["category"],
            "Column(s)": r.get("column", ", ".join(r.get("columns", []))),
            "Count": r.get("count"),
            "Action": r["action"],
        } for r in report["recommendations"]]
        if recommendations:
            st.dataframe(recommendations, hide_index=True, width="stretch")
        else:
            st.info("No recommendations from the current evidence.")

    with trace_tab:
        st.info("Deterministic local planner · allowlisted tools · no external LLM calls")
        st.dataframe(report["tool_trace"], hide_index=True, width="stretch")
        for limitation in report["limitations"]:
            st.text("• " + limitation)
        st.caption(report["row_numbering"])

    st.download_button(
        "Download evidence report (JSON)",
        data=json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False),
        file_name="data_quality_report.json",
        mime="application/json",
        on_click="ignore",
        help="Review before sharing: column names and aggregate statistics may themselves be sensitive.",
    )


def main() -> None:
    st.set_page_config(page_title="Data Quality Analyst | Portfolio Demo", page_icon="🔍", layout="wide")
    st.caption("DATA QUALITY / ANALYTICS ENGINEERING")
    st.title("Data Quality Analyst Agent", anchor=False)
    st.markdown("Audit a CSV before it enters a business reporting pipeline.")
    with st.container(horizontal=True):
        st.badge("Read-only", icon=":material/lock:", color="green")
        st.badge("4 deterministic tools", icon=":material/checklist:", color="blue")
        st.badge("No external LLM", icon=":material/dns:", color="gray")
    st.caption("Portfolio learning build · Python · Streamlit · FastAPI (local)")
    st.sidebar.header("Audit workspace")
    st.sidebar.caption("Load → profile → validate → human review")
    st.sidebar.markdown("### Demo safeguards")
    st.sidebar.markdown(
        "- Read-only analysis\n- No API key or external LLM\n- No intentional persistence or logging of inputs\n"
        "- 1 MB CSV • 20,000 rows • 50 columns\n- [Source repository](https://github.com/AK-1809-TRIGGER/Data-quality-agent)"
    )
    render_business_case()
    render_benchmark()
    st.markdown("### Dataset")
    st.caption("Explore missing fields, duplicate records, validation rules, and robust outlier evidence.")
    source = st.radio("Choose a dataset", ["Synthetic orders sample", "Upload a non-sensitive CSV"], horizontal=True)
    if source == "Synthetic orders sample":
        st.caption("Synthetic demonstration data. Results are not measured business or client outcomes.")
        with st.expander("Inspect the synthetic sample and its validation contract"):
            st.code(SAMPLE_CSV.read_text(encoding="utf-8"), language="csv")
            st.code(SAMPLE_SCHEMA.read_text(encoding="utf-8"), language="json")
        report = audit(SAMPLE_CSV.read_bytes(), SAMPLE_SCHEMA.read_bytes())
        render_report(report)
    else:
        st.warning(
            "This public app processes uploads on its hosting server. "
            "Use only synthetic, anonymized, or otherwise non-sensitive data; "
            "never upload personal, confidential, or proprietary records."
        )
        upload = st.file_uploader("CSV file (UTF-8, 1 MB maximum)", type=["csv"])
        schema_text = st.text_area("Optional JSON validation contract (100 KB maximum)",
                                   placeholder='{"columns":{"amount":{"type":"number","min":0}}}')
        allowed = st.checkbox("I confirm this file is non-sensitive and may be processed on the hosting server.")
        if st.button("Run read-only audit", type="primary", disabled=not (upload and allowed)):
            try:
                schema_raw = schema_text.encode("utf-8") if schema_text.strip() else None
                report = audit(upload.getvalue(), schema_raw)
            except InputError as exc:
                st.error(str(exc))
            else:
                render_report(report)

    st.divider()
    st.caption("Evidence-first analytics · No automatic data modifications. Review findings before acting.")
    st.markdown(f"[Source & documentation]({REPO_URL}) · [Interview guide]({REPO_URL}/blob/main/INTERVIEW_GUIDE.md)")


if __name__ == "__main__":
    main()
