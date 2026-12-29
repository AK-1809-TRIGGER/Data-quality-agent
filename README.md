# Data Quality Analyst Agent

**[Open live Streamlit demo](https://abhi-data-quality.streamlit.app/)** · Audit the synthetic CSV and review check evidence.

**Read-only CSV auditing for reliable business reporting.** A portfolio learning build (AI-assisted) that turns a messy export into a structured evidence report with prioritized, human-reviewable remediation suggestions. It separates tool selection from deterministic calculations: the planner never invents counts.

<p>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI optional local UI" src="https://img.shields.io/badge/FastAPI-local%20UI-009688?logo=fastapi&logoColor=white">
  <img alt="Local by default" src="https://img.shields.io/badge/Planner-local%20by%20default-195b43">
</p>

## Why this project?

Dashboards are vulnerable to duplicate orders, malformed dates, invalid quantities, missing customer fields and unusual values. Cleaning everything automatically can be worse than doing nothing. This assistant surfaces precisely what to review before the dataset enters a reporting pipeline.

## Architecture

```mermaid
flowchart LR
    A[CSV + optional schema] --> B[Bounded parser]
    B --> C[Immutable dataset]
    B --> D[Planner: local by default]
    D --> E[Allowlisted controller]
    C --> E
    E --> F[Column profiling]
    E --> G[Exact duplicates]
    E --> H[Schema checks]
    E --> I[Robust outlier checks]
    F --> J[Evidence + trace]
    G --> J
    H --> J
    I --> J
    J --> K[Human review recommendations]
    K --> L[CLI JSON / local FastAPI UI]
```

The deterministic default planner selects four named tools; the optional OpenAI function-tool planner can select their order. The controller accepts only those four tools with empty argument objects, executes each at most once, and fills in missing checks locally. The report always derives from tool outputs, not generated prose.

| Tool | Method |
| --- | --- |
| Column profile | Observed type, blank/missing count and rate, distinct nonblank count, numeric parse count |
| Duplicate detection | Exact equality on the original row strings, excluding first occurrences |
| Schema validation | Explicit required/type/min/max rules; missing and extra columns |
| Outlier flagging | Modified z-score using median absolute deviation; outer IQR fence if MAD = 0 |
| Review recommendations | Deterministic messages grounded in the evidence and capped example row indices |

No row values are included in the report. Column names and aggregate statistics may themselves be sensitive; the report stays local unless you choose to share it.

## Quick start — no packages or keys required

Python 3.11 or later (tested on Python 3.12):

```bash
python -m dq_agent fixtures/orders.csv --schema fixtures/orders.schema.json
python -m unittest discover -s tests -v
```

For a CI step that fails if human review is needed:

```bash
python -m dq_agent fixtures/orders.csv --schema fixtures/orders.schema.json --fail-on-issues
```

Exit code `0`: report generated; `1`: flags detected with `--fail-on-issues`; `2`: invalid input/configuration.

## Streamlit portfolio demo (optional, no API keys)

Run the interactive version locally:

```bash
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
python -m unittest discover -s tests_streamlit -v
```

This entry point reuses the same read-only engine as the CLI and FastAPI adapters. It opens directly on synthetic order records and offers an aggregate quality report, evidence tables, human-review recommendations, a deterministic execution trace, and a JSON download. The public-demo upload is intentionally capped at 1 MB, 20,000 rows and 50 columns, and requires an explicit non-sensitive-data confirmation. No raw upload data is displayed, intentionally persisted, or sent to an external LLM. On a hosted app the hosting server still receives the upload: **never upload personal, confidential, or proprietary data**.

For Streamlit Community Cloud, select this repository, branch `main`, main file path `streamlit_app.py`, and Python 3.12. The app uses the pinned dependency in `requirements.txt`; no secrets, paid APIs or cloud resources need to be configured.

## Local web UI + REST API (optional)

```bash
python -m pip install -r requirements-api.txt
python -m uvicorn dq_agent.api:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000**. Upload the synthetic orders CSV and optionally paste the contents of its schema JSON. The UI shows summary cards, a column profile, review recommendations, execution trace and raw evidence. Interactive API docs: **http://127.0.0.1:8000/docs**.

```bash
curl -X POST http://127.0.0.1:8000/analyze \
  -F 'csv_file=@fixtures/orders.csv' \
  --form-string "contract_json=$(cat fixtures/orders.schema.json)"
```

The API runs the local planner only and is intended to bind to localhost. It has no authentication, rate limiting or production upload gateway; do not expose it publicly as-is.

## Example result (reproducible, synthetic data)

The checked-in sample contains 16 order records. Running the CLI on the fixture returns:

| Observed check | Actual sample result |
| --- | --- |
| Rows / columns | 16 / 5 |
| Blank fields | 1 (segment, data row 12) |
| Extra exact duplicates | 1 (row 11 duplicates row 10) |
| Schema flags | 4 (invalid date, invalid quantity, quantity below minimum, missing required segment) |
| Numeric review flags | 3 (2 quantity flags, 1 amount flag; they overlap with other checks) |
| Tool trace | 4 successful local tool calls |
| Human review | Required; 8 evidence-based recommendations |

The full generated artifact is in [examples/fixture_report.json](examples/fixture_report.json). Results concern this synthetic dataset only; they are not production metrics or measured client impact.

## Optional model tool calling

The local planner requires no API and makes no network calls. To explicitly opt into an OpenAI planner, use a model that supports function tools and set your own `OPENAI_API_KEY` securely:

```bash
python -m dq_agent fixtures/orders.csv --schema fixtures/orders.schema.json \
  --planner openai --model YOUR_FUNCTION_TOOL_MODEL
```

**Privacy boundary:** this performs at most one request to OpenAI's Chat Completions API and may incur API costs. The request includes only row count, pseudonymous column IDs (such as `c0`), presence of a contract and its expected type. It does **not** include raw rows, original column names, bounds, filenames, or tool results. Model tool proposals are untrusted and validated before running. Invalid responses, missing checks or API failures fall back to the deterministic local plan. The model cannot modify files, make arbitrary requests, or bypass the allowlist. A mocked request/response test verifies this integration logic without network; no live model inference has been tested.

## Data contract

An optional JSON mapping supports `integer`, `number`, `boolean`, `date` (ISO YYYY-MM-DD), and `string`. Each column requires a `type`; `required` governs nonblank values; `min` and `max` apply to numeric columns.

```json
{
  "columns": {
    "order_id": {"type": "string", "required": true},
    "amount": {"type": "number", "required": true, "min": 0}
  }
}
```

Blank or whitespace-only fields are missing; the literal strings NA, N/A, NULL, and none are not silently treated as missing. Malformed CSV, duplicate headers, ragged rows, non-UTF-8 inputs, and over-limit files fail clearly.

## Testing and limitations

- 25 core/API regression tests and 4 Streamlit tests passed on the hardened build. See [performance and operating envelope](PERFORMANCE.md) for the reproducible 499,500-cell stress fixture, exact report checks, and measured 60.6% lower peak RSS. [Verified CI run](https://github.com/AK-1809-TRIGGER/Data-quality-agent/actions/runs/52546518473).
- The CSV limit is 5,000,000 bytes, 100,000 records and 200 columns; this intentionally keeps the in-memory review bounded.
- Exact duplicate rows may represent valid repeated business events. Inferred types are descriptive, not rules.
- Robust outlier checks require at least eight numeric values and skip insufficient variation. Very large-magnitude values are scaled for numerical stability. Flags do not imply an error or fraud.
- An explicit schema is needed to detect business validity; a local user still decides whether and how to remediate. No transformations are implemented.
- No production authentication or private production cloud deployment is claimed. See the [container and private AWS/GCP deployment checklist](DEPLOYMENT.md); the Docker build itself has not been tested.

Read the [interview guide](INTERVIEW_GUIDE.md) before adding any claims about the build to a résumé.
