"""CLI: python -m dq_agent <file.csv> [--schema <schema.json>]."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .agent import analyze, make_openai_planner
from .data import InputError, read_csv, read_schema


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Read-only CSV data-quality analyst")
    parser.add_argument("csv_file", type=Path)
    parser.add_argument("--schema", type=Path, help="Optional JSON column contract.")
    parser.add_argument("--planner", choices=["local", "openai"], default="local",
                        help="OpenAI explicitly opts into sending pseudonymized aggregate metadata to its API.")
    parser.add_argument("--model", help="An OpenAI model supporting function tools; required for --planner openai.")
    parser.add_argument("--fail-on-issues", action="store_true",
                        help="Return code 1 if review is required (report still emitted).")
    args = parser.parse_args(argv)
    try:
        dataset = read_csv(args.csv_file)
        schema = read_schema(args.schema)
        planner = make_openai_planner(args.model or "") if args.planner == "openai" else None
        report = analyze(dataset, schema, planner, args.planner)
    except (InputError, OSError, ValueError) as exc:
        print(f"Input/configuration error: {exc}", file=sys.stderr)
        return 2
    json.dump(report, sys.stdout, ensure_ascii=True, indent=2, allow_nan=False)
    print()
    return int(args.fail_on_issues and report["review_required"])


if __name__ == "__main__":
    raise SystemExit(main())
