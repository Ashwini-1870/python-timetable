"""Deterministic CSV, TSV, and JSON teaching load parser."""

from __future__ import annotations

import csv
import io
import json
from typing import Any, Optional

from src.models import FixedSlotSpec, SessionType, TeachingLoadEntry


def _normalize_header(key: str) -> str:
    return key.strip().lower().replace(" ", "_").replace("-", "_")


def _first_present(row: dict[str, Any], keys: tuple[str, ...], default: Any = None) -> Any:
    for k in keys:
        if k in row and row[k] not in (None, ""):
            return row[k]
    return default


def _coerce_load_row(raw_row: dict[str, Any], idx: int) -> TeachingLoadEntry:
    row = {_normalize_header(str(k)): v for k, v in raw_row.items() if k is not None}

    load_id = str(_first_present(row, ("id", "load_id", "allocation_id"), f"LOAD-{idx:04d}")).strip()
    class_id = str(_first_present(row, ("class_id", "class", "division", "division_id"), "")).strip()
    subject_code = str(_first_present(row, ("subject_code", "course_code", "subject"), "")).strip()
    subject_name = str(_first_present(row, ("subject_name", "course_name", "title"), subject_code)).strip()

    raw_type = str(_first_present(row, ("session_type", "type", "component"), "LECTURE")).strip().upper()
    session_type = SessionType.PRACTICAL if raw_type in ("PRACTICAL", "PRAC", "LAB", "LABORATORY") else SessionType.LECTURE

    weekly_hours = int(_first_present(row, ("weekly_hours", "hours", "hrs_per_week"), 2 if session_type == SessionType.PRACTICAL else 3))
    teacher_id = str(_first_present(row, ("teacher_id", "faculty_id", "teacher", "faculty"), "")).strip()

    cand_teachers_raw = _first_present(row, ("candidate_teacher_ids", "eligible_teachers"), None)
    if isinstance(cand_teachers_raw, list):
        candidate_teacher_ids = [str(t).strip() for t in cand_teachers_raw if str(t).strip()]
    elif isinstance(cand_teachers_raw, str) and cand_teachers_raw.strip():
        candidate_teacher_ids = [t.strip() for t in cand_teachers_raw.split("|") if t.strip()]
    else:
        candidate_teacher_ids = []

    batch_raw = _first_present(row, ("batch_id", "batch"), None)
    batch_id = str(batch_raw).strip() if batch_raw not in (None, "") else None

    tags_raw = _first_present(row, ("required_room_tags", "room_tags", "tags"), None)
    if isinstance(tags_raw, list):
        tags = [str(t).strip().lower() for t in tags_raw if str(t).strip()]
    elif isinstance(tags_raw, str) and tags_raw.strip():
        tags = [t.strip().lower() for t in tags_raw.replace("|", ",").split(",") if t.strip()]
    else:
        tags = []

    fixed_slot: Optional[FixedSlotSpec] = None
    if isinstance(row.get("fixed_slot"), dict):
        fixed_slot = FixedSlotSpec.model_validate(row["fixed_slot"])  # type: ignore[assignment]
    else:
        f_day = _first_present(row, ("fixed_day",), None)
        f_per = _first_present(row, ("fixed_period", "fixed_start_period"), None)
        if f_day is not None and f_per is not None:
            f_room = _first_present(row, ("fixed_room_id", "fixed_room"), None)
            fixed_slot = FixedSlotSpec(
                day=int(f_day),
                start_period=int(f_per),
                room_id=str(f_room).strip() if f_room not in (None, "") else None,
            )

    return TeachingLoadEntry(
        id=load_id,
        class_id=class_id,
        subject_code=subject_code,
        subject_name=subject_name,
        session_type=session_type,
        weekly_hours=weekly_hours,
        teacher_id=teacher_id,
        candidate_teacher_ids=candidate_teacher_ids,
        batch_id=batch_id,
        required_room_tags=tags,
        fixed_slot=fixed_slot,
        is_fixed=(fixed_slot is not None) or str(row.get("is_fixed", "")).lower() in ("true", "1", "yes"),
    )


def parse_raw_teaching_load_rows(file_content: str, format: str = "csv") -> list[dict[str, Any]]:
    """Parse .csv, .tsv, or .json rows into normalized raw dictionaries ready for reconciliation."""
    fmt = format.strip().lower().lstrip(".")
    if fmt == "json":
        payload = json.loads(file_content)
        if isinstance(payload, dict):
            rows = payload.get("teaching_loads") or payload.get("rows") or []
        elif isinstance(payload, list):
            rows = payload
        else:
            raise ValueError("JSON teaching load must be a list of objects or contain 'teaching_loads'.")
        return [dict(r) for r in rows]

    delimiter = "\t" if fmt == "tsv" else ","
    reader = csv.DictReader(io.StringIO(file_content.strip()), delimiter=delimiter)
    if not reader.fieldnames:
        raise ValueError(f"Empty or malformed {fmt.upper()} header.")
    out: list[dict[str, Any]] = []
    for row in reader:
        if any(v and str(v).strip() for v in row.values()):
            out.append(dict(row))
    return out


def parse_teaching_load_csv(file_content: str, format: str = "csv") -> list[TeachingLoadEntry]:
    """Parse .csv, .tsv, or .json teaching load files into validated Pydantic TeachingLoadEntry models."""
    raw_rows = parse_raw_teaching_load_rows(file_content, format=format)
    return [_coerce_load_row(row, idx) for idx, row in enumerate(raw_rows, start=1)]
