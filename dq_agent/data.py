"""Bounded, strict CSV ingestion and explicit validation contracts."""

from __future__ import annotations

import csv
import io
import json
import math
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

MAX_BYTES = 5_000_000
MAX_ROWS = 100_000
MAX_COLUMNS = 200
MAX_SCHEMA_BYTES = 100_000
KINDS = {"integer", "number", "boolean", "date", "string"}
NULL_TOKENS = {""}


class InputError(ValueError):
    """Invalid input; safe to show to the person supplying the file."""


@dataclass(frozen=True)
class Dataset:
    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]

    def values(self, col: int):
        return (row[col] for row in self.rows)

    def aliases(self) -> dict[str, str]:
        return {f"c{i}": name for i, name in enumerate(self.columns)}


def parse_csv(raw: bytes) -> Dataset:
    if len(raw) > MAX_BYTES:
        raise InputError(f"CSV exceeds {MAX_BYTES:,} bytes.")
    try:
        s = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InputError("CSV must be UTF-8 or UTF-8 with BOM.") from exc
    if "\x00" in s:
        raise InputError("CSV contains a NUL byte.")
    try:
        reader = csv.reader(io.StringIO(s, newline=""), strict=True)
        header = next(reader, None)
        if header is None or not header:
            raise InputError("CSV needs a header row.")
        if len(header) > MAX_COLUMNS:
            raise InputError(f"CSV exceeds {MAX_COLUMNS} columns.")
        # Preserve literal field names (including spacing) for an explicit schema;
        # reject empty and exactly duplicated names rather than silently renaming.
        if any(not x.strip() for x in header):
            raise InputError("CSV contains a blank header.")
        if len(set(header)) != len(header):
            raise InputError("CSV contains duplicate header names.")
        rows = []
        for i, row in enumerate(reader, start=1):
            if i > MAX_ROWS:
                raise InputError(f"CSV exceeds {MAX_ROWS:,} data rows.")
            if len(row) != len(header):
                raise InputError(f"Data row {i} has {len(row)} fields; expected {len(header)}.")
            rows.append(tuple(row))
        return Dataset(tuple(header), tuple(rows))
    except csv.Error as exc:
        raise InputError("CSV is malformed or a field exceeds the CSV parser limit.") from exc


def read_csv(path: Path) -> Dataset:
    with path.open("rb") as f:
        return parse_csv(f.read(MAX_BYTES + 1))


def is_null(value: str) -> bool:
    return value.strip() in NULL_TOKENS


def parse_value(value: str, kind: str) -> Any:
    s = value.strip()
    if is_null(value):
        raise ValueError("null")
    if kind == "integer":
        if not re.fullmatch(r"[+-]?\d+", s):
            raise ValueError("integer")
        return int(s)
    if kind == "number":
        f = float(s)
        if not math.isfinite(f):
            raise ValueError("nonfinite")
        return f
    if kind == "boolean":
        if s.lower() not in {"true", "false", "yes", "no"}:
            raise ValueError("boolean")
        return s.lower() in {"true", "yes"}
    if kind == "date":
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            raise ValueError("date")
        return date.fromisoformat(s)
    if kind == "string":
        return value
    raise ValueError("unknown type")


def numeric_value(value: str) -> float | None:
    try:
        return parse_value(value, "number")
    except (ValueError, OverflowError):
        return None


def infer_kind(values: list[str]) -> str:
    nonnull = [v for v in values if not is_null(v)]
    if not nonnull:
        return "unknown"
    for kind in ("integer", "number", "boolean", "date"):
        try:
            for v in nonnull:
                parse_value(v, kind)
        except (ValueError, OverflowError):
            continue
        return kind
    return "string"


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        key.encode("utf-8")  # Reject unpaired Unicode surrogates before report serialization.
        if key in result:
            raise InputError("Schema contains duplicate JSON keys.")
        result[key] = value
    return result


def _reject_json_constant(_: str) -> Any:
    raise InputError("Schema must not contain nonfinite JSON constants.")


def parse_schema(raw: bytes) -> dict[str, dict[str, Any]]:
    if len(raw) > MAX_SCHEMA_BYTES:
        raise InputError("Schema exceeds 100 KB.")
    try:
        schema = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_json_object,
                            parse_constant=_reject_json_constant)
    except InputError:
        raise
    except (ValueError, RecursionError) as exc:
        raise InputError("Schema must be valid UTF-8 JSON.") from exc
    if not isinstance(schema, dict) or set(schema) != {"columns"}:
        raise InputError('Schema must be an object with only the key "columns".')
    result = schema["columns"]
    if not isinstance(result, dict) or not result or len(result) > MAX_COLUMNS:
        raise InputError("Schema columns must be a nonempty mapping of at most 200 columns.")
    for name, rule in result.items():
        if not isinstance(name, str) or not name.strip() or not isinstance(rule, dict):
            raise InputError("Invalid schema column name or rules.")
        if set(rule) - {"type", "required", "min", "max"}:
            raise InputError("Schema supports type, required, min and max only.")
        if not isinstance(rule.get("type"), str) or rule["type"] not in KINDS:
            raise InputError("Each schema column requires a valid type.")
        if "required" in rule and type(rule["required"]) is not bool:
            raise InputError("required must be a boolean.")
        bounds = []
        for key in ("min", "max"):
            if key in rule:
                v = rule[key]
                if rule["type"] not in {"number", "integer"} or type(v) not in {int, float}:
                    raise InputError("Numeric bounds are only allowed for integer/number columns.")
                try:
                    finite = math.isfinite(v)
                except OverflowError:
                    finite = False
                if not finite:
                    raise InputError("Numeric bounds must be finite.")
                bounds.append(v)
        if len(bounds) == 2 and bounds[0] > bounds[1]:
            raise InputError("min cannot exceed max.")
    return result


def read_schema(path: Path | None) -> dict[str, dict[str, Any]] | None:
    if path is None:
        return None
    with path.open("rb") as f:
        return parse_schema(f.read(MAX_SCHEMA_BYTES + 1))
