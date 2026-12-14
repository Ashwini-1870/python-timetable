"""Deterministic MariaDB/MySQL .sql dump parser for timetable entities and teaching loads."""

from __future__ import annotations

import re
from typing import Any, Optional

from src.models import (
    Batch,
    ClassDivision,
    FixedSlotSpec,
    Room,
    RoomType,
    ScheduleConfig,
    SessionType,
    Subject,
    Teacher,
    TeachingLoadEntry,
    TimeSlot,
    TimetableProblem,
)

_CREATE_TABLE_RE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?`?(?P<table>[A-Za-z0-9_]+)`?\s*\((?P<body>.*?)\)\s*(?:ENGINE|CHARSET|COMMENT|;)",
    re.IGNORECASE | re.DOTALL,
)

_INSERT_RE = re.compile(
    r"INSERT\s+(?:IGNORE\s+)?INTO\s+`?(?P<table>[A-Za-z0-9_]+)`?\s*(?:\((?P<cols>[^)]+)\))?\s*VALUES\s*(?P<values>.*?);",
    re.IGNORECASE | re.DOTALL,
)


def _strip_sql_comments(sql: str) -> str:
    out: list[str] = []
    i = 0
    n = len(sql)
    in_single = False
    in_double = False
    while i < n:
        ch = sql[i]
        if in_single:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(sql[i + 1])
                i += 2
                continue
            if ch == "'":
                if i + 1 < n and sql[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                in_single = False
            i += 1
        elif in_double:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(sql[i + 1])
                i += 2
                continue
            if ch == '"':
                in_double = False
            i += 1
        else:
            if ch == "'":
                in_single = True
                out.append(ch)
                i += 1
            elif ch == '"':
                in_double = True
                out.append(ch)
                i += 1
            elif ch == "-" and i + 1 < n and sql[i + 1] == "-":
                nl = sql.find("\n", i)
                if nl == -1:
                    break
                i = nl + 1
                out.append("\n")
            elif ch == "#":
                nl = sql.find("\n", i)
                if nl == -1:
                    break
                i = nl + 1
                out.append("\n")
            elif ch == "/" and i + 1 < n and sql[i + 1] == "*":
                end = sql.find("*/", i + 2)
                if end == -1:
                    break
                i = end + 2
                out.append(" ")
            else:
                out.append(ch)
                i += 1
    return "".join(out)


def _parse_create_columns(body: str) -> list[str]:
    cols: list[str] = []
    depth = 0
    current: list[str] = []
    in_quote: Optional[str] = None
    for ch in body:
        if in_quote:
            current.append(ch)
            if ch == in_quote:
                in_quote = None
            continue
        if ch in ("'", '"', "`"):
            in_quote = ch
            current.append(ch)
        elif ch == "(":
            depth += 1
            current.append(ch)
        elif ch == ")":
            depth -= 1
            current.append(ch)
        elif ch == "," and depth == 0:
            line = "".join(current).strip()
            current.clear()
            if line:
                upper = line.upper()
                if not upper.startswith(("PRIMARY ", "UNIQUE ", "KEY ", "INDEX ", "CONSTRAINT ", "FOREIGN ")):
                    col_name = line.split()[0].strip("`\"'")
                    cols.append(col_name.lower())
        else:
            current.append(ch)
    tail = "".join(current).strip()
    if tail:
        upper = tail.upper()
        if not upper.startswith(("PRIMARY ", "UNIQUE ", "KEY ", "INDEX ", "CONSTRAINT ", "FOREIGN ")):
            cols.append(tail.split()[0].strip("`\"'").lower())
    return cols


def _parse_values_tuples(values_str: str) -> list[list[Any]]:
    rows: list[list[Any]] = []
    i = 0
    n = len(values_str)

    def skip_ws_and_comma() -> None:
        nonlocal i
        while i < n and values_str[i] in " \t\r\n,":
            i += 1

    while i < n:
        skip_ws_and_comma()
        if i >= n:
            break
        if values_str[i] != "(":
            i += 1
            continue
        i += 1  # consume '('
        row: list[Any] = []
        while i < n:
            while i < n and values_str[i] in " \t\r\n":
                i += 1
            if i >= n:
                break
            if values_str[i] == ")":
                i += 1
                break
            ch = values_str[i]
            if ch in ("'", '"'):
                quote = ch
                i += 1
                buf: list[str] = []
                while i < n:
                    c = values_str[i]
                    if c == "\\" and i + 1 < n:
                        nxt = values_str[i + 1]
                        escape_map = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", "'": "'", '"': '"'}
                        buf.append(escape_map.get(nxt, nxt))
                        i += 2
                        continue
                    if c == quote:
                        if i + 1 < n and values_str[i + 1] == quote:
                            buf.append(quote)
                            i += 2
                            continue
                        i += 1
                        break
                    buf.append(c)
                    i += 1
                row.append("".join(buf))
            else:
                start = i
                while i < n and values_str[i] not in ",)":
                    i += 1
                token = values_str[start:i].strip()
                upper = token.upper()
                if upper == "NULL" or token == "":
                    row.append(None)
                elif upper == "TRUE":
                    row.append(True)
                elif upper == "FALSE":
                    row.append(False)
                else:
                    try:
                        if "." in token:
                            row.append(float(token))
                        else:
                            row.append(int(token))
                    except ValueError:
                        row.append(token)
            while i < n and values_str[i] in " \t\r\n":
                i += 1
            if i < n and values_str[i] == ",":
                i += 1
        rows.append(row)
    return rows


def _parse_blocked_slots(raw: Any) -> list[TimeSlot]:
    if not raw:
        return []
    if isinstance(raw, list):
        out: list[TimeSlot] = []
        for item in raw:
            if isinstance(item, dict) and "day" in item and "period" in item:
                out.append(TimeSlot(day=int(item["day"]), period=int(item["period"])))
        return out
    text = str(raw).strip()
    if not text:
        return []
    slots: list[TimeSlot] = []
    for part in re.split(r"[;|,]", text):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^(\d+)\s*[:\-/]\s*(\d+)$", part)
        if m:
            slots.append(TimeSlot(day=int(m.group(1)), period=int(m.group(2))))
    return slots


def _parse_tags(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(x).strip().lower() for x in raw if str(x).strip()]
    return [p.strip().lower() for p in str(raw).split(",") if p.strip()]


def parse_sql_database_dump(sql_content: str) -> TimetableProblem:
    """Parse MariaDB/MySQL .sql dump INSERT INTO statements into a validated TimetableProblem."""
    cleaned = _strip_sql_comments(sql_content)

    table_schemas: dict[str, list[str]] = {}
    for match in _CREATE_TABLE_RE.finditer(cleaned):
        tname = match.group("table").lower()
        table_schemas[tname] = _parse_create_columns(match.group("body"))

    table_rows: dict[str, list[dict[str, Any]]] = {}
    for match in _INSERT_RE.finditer(cleaned):
        tname = match.group("table").lower()
        cols_raw = match.group("cols")
        if cols_raw:
            cols = [c.strip().strip("`\"'").lower() for c in cols_raw.split(",")]
        else:
            cols = table_schemas.get(tname, [])
        tuples = _parse_values_tuples(match.group("values"))
        bucket = table_rows.setdefault(tname, [])
        for row_vals in tuples:
            if cols and len(cols) == len(row_vals):
                bucket.append(dict(zip(cols, row_vals)))
            else:
                bucket.append({f"col_{idx}": val for idx, val in enumerate(row_vals)})

    config = ScheduleConfig()
    for cfg_table in ("schedule_config", "config", "settings"):
        for r in table_rows.get(cfg_table, []):
            days_raw = r.get("days")
            days = (
                [d.strip() for d in str(days_raw).split(",") if d.strip()]
                if days_raw
                else config.days
            )
            breaks_raw = r.get("break_periods")
            breaks = (
                [int(x.strip()) for x in str(breaks_raw).split(",") if x.strip().isdigit()]
                if breaks_raw is not None and str(breaks_raw).strip()
                else config.break_periods
            )
            config = ScheduleConfig(
                days=days,
                periods_per_day=int(r.get("periods_per_day") or config.periods_per_day),
                break_periods=breaks,
                max_daily_practicals_per_batch=int(
                    r.get("max_daily_practicals_per_batch") or config.max_daily_practicals_per_batch
                ),
            )

    teachers: list[Teacher] = []
    for tname in ("teachers", "faculty", "staff"):
        for r in table_rows.get(tname, []):
            tid = str(r.get("id") or r.get("teacher_id") or r.get("faculty_id") or r.get("code") or "").strip()
            if not tid:
                continue
            name = str(r.get("name") or r.get("teacher_name") or r.get("full_name") or tid).strip()
            teachers.append(
                Teacher(
                    id=tid,
                    name=name,
                    short_code=str(r.get("short_code") or r.get("code") or tid).strip(),
                    max_daily_hours=int(r.get("max_daily_hours") or 6),
                    max_weekly_hours=int(r.get("max_weekly_hours") or 20),
                    blocked_slots=_parse_blocked_slots(r.get("blocked_slots")),
                )
            )

    rooms: list[Room] = []
    for r in table_rows.get("rooms", []):
        rid = str(r.get("id") or r.get("room_id") or "").strip()
        if not rid:
            continue
        rtype_raw = str(r.get("room_type") or r.get("type") or "CLASSROOM").upper()
        rtype = RoomType.LABORATORY if "LAB" in rtype_raw else RoomType.CLASSROOM
        rooms.append(
            Room(
                id=rid,
                name=str(r.get("name") or r.get("room_name") or rid).strip(),
                room_type=rtype,
                capacity=int(r.get("capacity") or (30 if rtype == RoomType.LABORATORY else 70)),
                tags=_parse_tags(r.get("tags")),
                blocked_slots=_parse_blocked_slots(r.get("blocked_slots")),
            )
        )

    for cname in ("classrooms", "lecture_halls"):
        for r in table_rows.get(cname, []):
            rid = str(r.get("id") or r.get("room_id") or r.get("classroom_id") or "").strip()
            if not rid:
                continue
            rooms.append(
                Room(
                    id=rid,
                    name=str(r.get("name") or r.get("room_name") or rid).strip(),
                    room_type=RoomType.CLASSROOM,
                    capacity=int(r.get("capacity") or 70),
                    tags=_parse_tags(r.get("tags")),
                    blocked_slots=_parse_blocked_slots(r.get("blocked_slots")),
                )
            )

    for lname in ("laboratories", "labs"):
        for r in table_rows.get(lname, []):
            rid = str(r.get("id") or r.get("lab_id") or r.get("room_id") or "").strip()
            if not rid:
                continue
            rooms.append(
                Room(
                    id=rid,
                    name=str(r.get("name") or r.get("lab_name") or rid).strip(),
                    room_type=RoomType.LABORATORY,
                    capacity=int(r.get("capacity") or 30),
                    tags=_parse_tags(r.get("tags")),
                    blocked_slots=_parse_blocked_slots(r.get("blocked_slots")),
                )
            )

    classes: list[ClassDivision] = []
    for cname in ("classes", "divisions", "class_divisions"):
        for r in table_rows.get(cname, []):
            cid = str(r.get("id") or r.get("class_id") or r.get("division_id") or "").strip()
            if not cid:
                continue
            classes.append(
                ClassDivision(
                    id=cid,
                    name=str(r.get("name") or r.get("class_name") or cid).strip(),
                    year_group=str(r.get("year_group") or r.get("year") or "DS").strip(),
                    strength=int(r.get("strength") or r.get("capacity") or 60),
                    max_daily_hours=int(r.get("max_daily_hours") or 7),
                    blocked_slots=_parse_blocked_slots(r.get("blocked_slots")),
                )
            )

    batches: list[Batch] = []
    for bname in ("batches", "student_batches", "lab_batches"):
        for r in table_rows.get(bname, []):
            bid = str(r.get("id") or r.get("batch_id") or "").strip()
            cid = str(r.get("class_id") or r.get("division_id") or "").strip()
            if not bid or not cid:
                continue
            batches.append(
                Batch(
                    id=bid,
                    name=str(r.get("name") or r.get("batch_name") or bid).strip(),
                    class_id=cid,
                    strength=int(r.get("strength") or 22),
                )
            )

    subjects: list[Subject] = []
    seen_subjects: set[str] = set()
    for sname in ("subjects", "courses"):
        for r in table_rows.get(sname, []):
            scode = str(r.get("code") or r.get("subject_code") or "").strip()
            if not scode or scode in seen_subjects:
                continue
            seen_subjects.add(scode)
            subjects.append(
                Subject(
                    code=scode,
                    name=str(r.get("name") or r.get("subject_name") or scode).strip(),
                    max_daily_lectures=int(r.get("max_daily_lectures") or 1),
                )
            )

    teaching_loads: list[TeachingLoadEntry] = []
    load_idx = 0
    for tname in ("teaching_loads", "teaching_load", "allocations", "timetable_loads"):
        for r in table_rows.get(tname, []):
            load_idx += 1
            lid = str(r.get("id") or f"SQL-LOAD-{load_idx:04d}").strip()
            cid = str(r.get("class_id") or r.get("division_id") or "").strip()
            scode = str(r.get("subject_code") or "").strip()
            if not cid or not scode:
                continue
            stype_raw = str(r.get("session_type") or r.get("type") or "LECTURE").upper()
            stype = SessionType.PRACTICAL if "PRAC" in stype_raw or "LAB" in stype_raw else SessionType.LECTURE
            tid = str(r.get("teacher_id") or r.get("faculty_id") or "").strip()
            bid_raw = r.get("batch_id")
            bid = str(bid_raw).strip() if bid_raw not in (None, "") else None
            wh = int(r.get("weekly_hours") or r.get("hours") or (2 if stype == SessionType.PRACTICAL else 3))

            fixed_slot: Optional[FixedSlotSpec] = None
            f_day = r.get("fixed_day")
            f_per = r.get("fixed_period")
            if f_day is not None and f_per is not None and str(f_day).strip() != "" and str(f_per).strip() != "":
                fixed_slot = FixedSlotSpec(
                    day=int(f_day),
                    start_period=int(f_per),
                    room_id=str(r["fixed_room_id"]).strip() if r.get("fixed_room_id") else None,
                )

            sname = str(r.get("subject_name") or scode).strip()
            if scode not in seen_subjects:
                seen_subjects.add(scode)
                subjects.append(Subject(code=scode, name=sname, max_daily_lectures=1))

            teaching_loads.append(
                TeachingLoadEntry(
                    id=lid,
                    class_id=cid,
                    subject_code=scode,
                    subject_name=sname,
                    session_type=stype,
                    weekly_hours=wh,
                    teacher_id=tid,
                    batch_id=bid,
                    required_room_tags=_parse_tags(r.get("required_room_tags") or r.get("tags")),
                    fixed_slot=fixed_slot,
                    is_fixed=(fixed_slot is not None) or bool(r.get("is_fixed")),
                )
            )

    return TimetableProblem(
        config=config,
        teachers=teachers,
        rooms=rooms,
        classes=classes,
        batches=batches,
        subjects=subjects,
        teaching_loads=teaching_loads,
    )
