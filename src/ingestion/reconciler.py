"""Reconciles extracted/imported teaching loads with classes, batches, teachers, subjects, and rooms."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Iterable, Optional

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
    TimetableProblem,
)


def _slug_id(text: str, prefix: str = "ID") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", text.strip()).strip("-").upper()
    return cleaned or prefix


def _normalize_class_ids(raw_class: str, default_dept: str = "DS") -> list[str]:
    """Split combined division labels like 'SY A & B', 'TE-CSE A, B & C', or 'SE-IT-A/B' into canonical class IDs."""
    text = raw_class.strip()
    if not text:
        return [f"{default_dept}-GEN" if default_dept else "GEN-A"]

    upper = text.upper()

    # Match patterns with 2+ division letters after a year/dept prefix, e.g.:
    # "SY A & B", "SY-DS-A & B", "TE-CSE A, B & C", "SE IT A / B / C", "SY-A-B", "TY-DS-A-B"
    multi_match = re.match(
        r"^(FY|SY|TY|BTECH|FE|SE|TE|BE|ME|MTECH|MCA|BCA)[\s\-]*([A-Z]{2,6})?[\s\-]*([A-Z0-9](?:\s*(?:&|AND|/|,)\s*[A-Z0-9])+)$",
        upper,
    )
    if multi_match:
        yr = multi_match.group(1)
        dept = multi_match.group(2) or default_dept
        divs_raw = multi_match.group(3)
        yr_fmt = "BTech" if yr == "BTECH" else ("MTech" if yr == "MTECH" else yr)
        div_tokens = [d.strip() for d in re.split(r"\s*(?:&|AND|/|,)\s*", divs_raw) if d.strip()]
        if len(div_tokens) > 1 and all(len(d) <= 2 for d in div_tokens):
            prefix = f"{yr_fmt}-{dept}" if dept else yr_fmt
            return [f"{prefix}-{d}" for d in div_tokens]

    dash_multi = re.match(
        r"^(FY|SY|TY|BTECH|FE|SE|TE|BE|ME|MTECH|MCA|BCA)(?:[\s\-]+([A-Z]{2,6}))?[\s\-]+([A-Z])[\s\-]+([A-Z])(?:[\s\-]+([A-Z]))?$",
        upper,
    )
    if dash_multi:
        yr = dash_multi.group(1)
        dept = dash_multi.group(2) or default_dept
        yr_fmt = "BTech" if yr == "BTECH" else ("MTech" if yr == "MTECH" else yr)
        prefix = f"{yr_fmt}-{dept}" if dept else yr_fmt
        divs = [dash_multi.group(3), dash_multi.group(4)]
        if dash_multi.group(5):
            divs.append(dash_multi.group(5))
        return [f"{prefix}-{d}" for d in divs]

    # Split general "&", "AND", or "/" separated full class names (e.g. "SY-DS-A & SY-DS-B", "TY-CSE-A / TY-CSE-B")
    if "&" in upper or " AND " in upper or "/" in upper or "," in upper:
        parts = [p.strip() for p in re.split(r"\s*(?:&|AND|/|,)\s*", upper) if p.strip()]
        if len(parts) > 1:
            # Inherit leading year/dept prefix from first part if subsequent parts are single letters/numbers
            first_single = re.match(r"^(FY|SY|TY|BTECH|FE|SE|TE|BE|ME|MTECH|MCA|BCA)[\s\-]*([A-Z]{2,6})?[\s\-]*([A-Z0-9]{1,2})$", parts[0])
            if first_single and all(len(p) <= 2 for p in parts[1:]):
                yr = first_single.group(1)
                dept = first_single.group(2) or default_dept
                yr_fmt = "BTech" if yr == "BTECH" else ("MTech" if yr == "MTECH" else yr)
                prefix = f"{yr_fmt}-{dept}" if dept else yr_fmt
                return [f"{prefix}-{first_single.group(3)}"] + [f"{prefix}-{p}" for p in parts[1:]]
            out: list[str] = []
            for p in parts:
                out.extend(_normalize_class_ids(p, default_dept=default_dept))
            return out

    # Normalize single division tokens like "SY-A", "SY-DS-A", "TE-CSE-B", "BTECH-DS"
    m_single = re.match(
        r"^(FY|SY|TY|BTECH|FE|SE|TE|BE|ME|MTECH|MCA|BCA)(?:[\s\-]+([A-Z]{2,6}))?(?:[\s\-]+([A-Z0-9]{1,2}))?$",
        upper,
    )
    if m_single:
        yr = m_single.group(1)
        tok2 = m_single.group(2)
        tok3 = m_single.group(3)
        yr_fmt = "BTech" if yr == "BTECH" else ("MTech" if yr == "MTECH" else yr)
        if tok2 and tok3:
            return [f"{yr_fmt}-{tok2}-{tok3}"]
        if tok2:
            if len(tok2) == 1:
                prefix = f"{yr_fmt}-{default_dept}" if default_dept else yr_fmt
                return [f"{prefix}-{tok2}"]
            return [f"{yr_fmt}-{tok2}"]
        return [f"{yr_fmt}-{default_dept}" if default_dept else yr_fmt]

    return [re.sub(r"\s+", "-", text.strip())]


def _expand_raw_row(raw: dict[str, Any], start_idx: int, default_dept: str = "DS") -> list[dict[str, Any]]:
    """Normalize a raw extracted/parsed row and split multi-division or batch-aggregated practical rows."""
    raw_hours_val = raw.get("weekly_hours")
    if raw_hours_val is not None and str(raw_hours_val).strip() != "":
        try:
            if int(float(raw_hours_val)) <= 0:
                return []
        except (TypeError, ValueError):
            pass

    class_raw = str(raw.get("class_id") or "GEN-A").strip()
    class_ids = _normalize_class_ids(class_raw, default_dept=default_dept)

    subject_code = str(raw.get("subject_code") or "").strip()
    subject_name = str(raw.get("subject_name") or subject_code).strip()
    if not subject_code:
        words = [w for w in re.split(r"[^A-Za-z0-9]+", subject_name.upper()) if w]
        subject_code = "".join(w[0] for w in words[:4]) or f"SUB{start_idx}"

    stype_raw = str(raw.get("session_type") or "LECTURE").strip().upper()
    session_type = (
        SessionType.PRACTICAL
        if ("PRAC" in stype_raw or "LAB" in stype_raw)
        else SessionType.LECTURE
    )

    weekly_hours = max(1, int(float(raw.get("weekly_hours") or (2 if session_type == SessionType.PRACTICAL else 3))))
    teacher_id_raw = str(raw.get("teacher_id") or "").strip()
    teacher_name = str(raw.get("teacher_name") or teacher_id_raw or f"Faculty {start_idx}").strip()
    if not teacher_id_raw:
        teacher_id_raw = _slug_id(teacher_name, prefix=f"T{start_idx:02d}")

    batch_raw = raw.get("batch_id")
    batch_id = str(batch_raw).strip() if batch_raw not in (None, "", "null", "None") else None
    tags = [str(t).strip().lower() for t in (raw.get("required_room_tags") or []) if str(t).strip()]
    fixed_slot = raw.get("fixed_slot")
    is_fixed = bool(raw.get("is_fixed")) or (fixed_slot is not None)

    expanded: list[dict[str, Any]] = []
    num_divs = len(class_ids)

    if session_type == SessionType.LECTURE:
        # Split weekly lecture hours across combined divisions (e.g., 6h for SY A & B -> 3h + 3h)
        base_hrs = weekly_hours // num_divs
        rem_hrs = weekly_hours % num_divs
        for i, cid in enumerate(class_ids):
            hrs = base_hrs + (1 if i < rem_hrs else 0)
            if hrs <= 0:
                continue
            expanded.append(
                {
                    "class_id": cid,
                    "subject_code": subject_code,
                    "subject_name": subject_name,
                    "session_type": SessionType.LECTURE,
                    "weekly_hours": hrs,
                    "teacher_id": teacher_id_raw,
                    "teacher_name": teacher_name,
                    "batch_id": None,
                    "required_room_tags": tags,
                    "fixed_slot": fixed_slot,
                    "is_fixed": is_fixed,
                }
            )
        return expanded

    # PRACTICAL: ensure even hours and expand across divisions and batches
    if weekly_hours % 2 != 0:
        weekly_hours += 1

    # If a specific single batch was explicitly provided on a single division, keep it
    if batch_id and num_divs == 1 and weekly_hours <= 4:
        expanded.append(
            {
                "class_id": class_ids[0],
                "subject_code": subject_code,
                "subject_name": subject_name,
                "session_type": SessionType.PRACTICAL,
                "weekly_hours": weekly_hours,
                "teacher_id": teacher_id_raw,
                "teacher_name": teacher_name,
                "batch_id": batch_id,
                "required_room_tags": tags,
                "fixed_slot": fixed_slot,
                "is_fixed": is_fixed,
            }
        )
        return expanded

    # Distribute total PR load blocks (2h each) across divisions and batches (3 batches/div default)
    total_blocks = weekly_hours // 2
    blocks_per_div = [total_blocks // num_divs for _ in range(num_divs)]
    for i in range(total_blocks % num_divs):
        blocks_per_div[i] += 1

    for cid, div_blocks in zip(class_ids, blocks_per_div):
        if div_blocks <= 0:
            continue
        # Distribute div_blocks across 3 batches (B1, B2, B3) evenly; if 4 blocks, use 4 batches or 4h/2h/2h
        # Creating up to 3 batches (or 4 if div_blocks == 4) ensures clean parallel lab scheduling
        num_batches = 4 if div_blocks == 4 else 3
        batch_blocks = [div_blocks // num_batches for _ in range(num_batches)]
        for b_i in range(div_blocks % num_batches):
            batch_blocks[b_i] += 1
        for b_idx, b_cnt in enumerate(batch_blocks, start=1):
            if b_cnt <= 0:
                continue
            expanded.append(
                {
                    "class_id": cid,
                    "subject_code": subject_code,
                    "subject_name": subject_name,
                    "session_type": SessionType.PRACTICAL,
                    "weekly_hours": b_cnt * 2,
                    "teacher_id": teacher_id_raw,
                    "teacher_name": teacher_name,
                    "batch_id": f"{cid}-B{b_idx}",
                    "required_room_tags": tags,
                    "fixed_slot": fixed_slot,
                    "is_fixed": is_fixed,
                }
            )
    return expanded


def reconcile_problem_with_rows(
    base_problem: TimetableProblem,
    raw_rows: Iterable[dict[str, Any]],
    mode: str = "replace",
    source_hint: str = "",
) -> TimetableProblem:
    """Build a self-consistent TimetableProblem from imported raw rows, auto-provisioning missing entities."""
    from collections import Counter

    raw_list = list(raw_rows)
    dept_counts: Counter[str] = Counter()
    hint_norm = re.sub(r"[^A-Z0-9]+", " ", (source_hint or "").upper())
    for m_hint in re.finditer(r"\b(CSE|IT|AIDS|AIML|ECE|ENTC|EXTC|MECH|CIVIL|COMP|DS)\b", hint_norm):
        dept_counts[m_hint.group(1)] += 10
    if "DATA SCIENCE" in hint_norm:
        dept_counts["DS"] += 10

    for r in raw_list:
        haystack = re.sub(r"[^A-Z0-9]+", " ", f"{r.get('class_id') or ''} {r.get('subject_name') or ''}".upper())
        for m_dept in re.finditer(r"\b(CSE|IT|AIDS|AIML|ECE|ENTC|EXTC|MECH|CIVIL|COMP|DS)\b", haystack):
            dept_counts[m_dept.group(1)] += 1
        if "DATA SCIENCE" in haystack:
            dept_counts["DS"] += 3
    inferred_dept = dept_counts.most_common(1)[0][0] if dept_counts else "DS"

    num_days = max(1, len(base_problem.config.days))
    usable_periods = max(
        1,
        base_problem.config.periods_per_day
        - len({p for p in base_problem.config.break_periods if 0 <= p < base_problem.config.periods_per_day}),
    )
    max_class_week_slots = num_days * usable_periods

    expanded_rows: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_list, start=1):
        expanded_rows.extend(_expand_raw_row(raw, idx, default_dept=inferred_dept))

    # If a combined/un-divided year-group (e.g. 'TY-DS', not ending in -A/-B/-C/-D) exceeds weekly slot capacity
    # OR already has explicit '-A' and '-B' divisions in the dataset (e.g. stray 'SY-DS' 1h row alongside 'SY-DS-A'/'SY-DS-B'),
    # distribute its workload cleanly into '-A' and '-B' divisions.
    raw_cls_lec: dict[str, int] = defaultdict(int)
    raw_cls_batch_pr: dict[tuple[str, str], int] = defaultdict(int)
    all_cids = {er["class_id"] for er in expanded_rows}
    for er in expanded_rows:
        cid = er["class_id"]
        if er["session_type"] == SessionType.LECTURE:
            raw_cls_lec[cid] += er["weekly_hours"]
        else:
            bid = er.get("batch_id") or f"{cid}-B1"
            raw_cls_batch_pr[(cid, bid)] += er["weekly_hours"]

    overloaded_undivided: set[str] = set()
    for cid in all_cids:
        if re.search(r"-[A-Z0-9]$", cid):
            continue
        has_ab = f"{cid}-A" in all_cids and f"{cid}-B" in all_cids
        max_b = max((h for (c, _), h in raw_cls_batch_pr.items() if c == cid), default=0)
        if has_ab or (raw_cls_lec[cid] + max_b > max_class_week_slots):
            overloaded_undivided.add(cid)

    if overloaded_undivided:
        resplit_rows: list[dict[str, Any]] = []
        odd_toggle: dict[str, int] = defaultdict(int)
        for er in expanded_rows:
            cid = er["class_id"]
            if cid not in overloaded_undivided:
                resplit_rows.append(er)
                continue
            divs = [f"{cid}-A", f"{cid}-B"]
            if er["session_type"] == SessionType.LECTURE:
                hrs = er["weekly_hours"]
                if hrs == 1:
                    target_cid = divs[odd_toggle[cid] % 2]
                    odd_toggle[cid] += 1
                    clone = dict(er)
                    clone["class_id"] = target_cid
                    resplit_rows.append(clone)
                else:
                    h_a = (hrs + 1) // 2
                    h_b = hrs - h_a
                    for target_cid, h_part in ((divs[0], h_a), (divs[1], h_b)):
                        if h_part > 0:
                            clone = dict(er)
                            clone["class_id"] = target_cid
                            clone["weekly_hours"] = h_part
                            resplit_rows.append(clone)
            else:
                # Practical: assign blocks alternately across A and B divisions, preserving clean batch IDs
                orig_bid = er.get("batch_id") or ""
                b_suffix = orig_bid.split("-")[-1] if "-" in orig_bid else "B1"
                if er["weekly_hours"] >= 4:
                    half = ((er["weekly_hours"] // 2) + 1) // 2 * 2
                    rem = er["weekly_hours"] - half
                    for target_cid, h_part in ((divs[0], half), (divs[1], rem)):
                        if h_part > 0:
                            clone = dict(er)
                            clone["class_id"] = target_cid
                            clone["batch_id"] = f"{target_cid}-{b_suffix}"
                            clone["weekly_hours"] = h_part
                            resplit_rows.append(clone)
                else:
                    target_cid = divs[odd_toggle[cid] % 2]
                    odd_toggle[cid] += 1
                    clone = dict(er)
                    clone["class_id"] = target_cid
                    clone["batch_id"] = f"{target_cid}-{b_suffix}"
                    resplit_rows.append(clone)
        expanded_rows = resplit_rows

    if mode == "merge":
        teacher_map = {t.id: t.model_validate(t.model_dump()) for t in base_problem.teachers}
        class_map = {c.id: c.model_validate(c.model_dump()) for c in base_problem.classes}
        batch_map = {b.id: b.model_validate(b.model_dump()) for b in base_problem.batches}
        subject_map = {s.code: s.model_validate(s.model_dump()) for s in base_problem.subjects}
        rooms = [r.model_validate(r.model_dump()) for r in base_problem.rooms]
        loads = [l.model_validate(l.model_dump()) for l in base_problem.teaching_loads]
    else:
        teacher_map = {}
        class_map = {}
        batch_map = {}
        subject_map = {}
        rooms = [r.model_validate(r.model_dump()) for r in base_problem.rooms]
        loads = []

    # Map existing teachers by lowercase name as well so name-only imports reuse IDs cleanly
    teacher_by_name = {t.name.strip().lower(): t.id for t in teacher_map.values()}
    base_teacher_by_name = {t.name.strip().lower(): t for t in base_problem.teachers}

    next_idx = len(loads) + 1
    for row in expanded_rows:
        t_id = row["teacher_id"]
        t_name = row["teacher_name"]
        t_name_key = t_name.strip().lower()
        if t_id not in teacher_map:
            if t_name_key in teacher_by_name:
                t_id = teacher_by_name[t_name_key]
            elif mode == "replace" and t_name_key in base_teacher_by_name:
                orig = base_teacher_by_name[t_name_key]
                t_id = orig.id
                teacher_map[t_id] = orig.model_validate(orig.model_dump())
                teacher_by_name[t_name_key] = t_id
            else:
                # Generate clean unique teacher code
                clean_id = _slug_id(t_id, prefix=f"T{len(teacher_map) + 1:02d}")
                if clean_id in teacher_map and teacher_map[clean_id].name.strip().lower() != t_name_key:
                    clean_id = f"{clean_id}_{len(teacher_map) + 1}"
                t_id = clean_id
                teacher_map[t_id] = Teacher(
                    id=t_id,
                    name=t_name,
                    short_code="".join(w[0] for w in t_name.split() if w)[:4].upper() or t_id[:4],
                    max_daily_hours=usable_periods,
                    max_weekly_hours=24,
                )
                teacher_by_name[t_name_key] = t_id

        cid = row["class_id"]
        if cid not in class_map:
            yg = cid.split("-")[0] if "-" in cid else cid
            class_map[cid] = ClassDivision(
                id=cid,
                name=cid,
                year_group=yg,
                strength=60,
                max_daily_hours=usable_periods,
            )

        bid: Optional[str] = row["batch_id"]
        if row["session_type"] == SessionType.PRACTICAL:
            if not bid:
                bid = f"{cid}-B1"
            if bid not in batch_map:
                batch_map[bid] = Batch(id=bid, name=bid, class_id=cid, strength=20)

        scode = row["subject_code"]
        sname = row["subject_name"]
        if scode not in subject_map:
            subject_map[scode] = Subject(code=scode, name=sname, max_daily_lectures=1)

        fs = row.get("fixed_slot")
        fixed_spec = FixedSlotSpec.model_validate(fs) if isinstance(fs, dict) else fs

        loads.append(
            TeachingLoadEntry(
                id=f"IMP-{next_idx:04d}",
                class_id=cid,
                subject_code=scode,
                subject_name=sname,
                session_type=row["session_type"],
                weekly_hours=row["weekly_hours"],
                teacher_id=t_id,
                batch_id=bid,
                required_room_tags=row["required_room_tags"],
                fixed_slot=fixed_spec,
                is_fixed=row["is_fixed"],
            )
        )
        next_idx += 1

    # Ensure every class with practicals has batches and adjust bounds so real-world loads are feasible
    teacher_weekly_req: dict[str, int] = defaultdict(int)
    class_subj_th: dict[tuple[str, str], int] = defaultdict(int)
    batch_prac_sessions: dict[str, int] = defaultdict(int)
    total_th_hours = 0
    total_pr_hours = 0

    for l in loads:
        teacher_weekly_req[l.teacher_id] += l.weekly_hours
        if l.session_type == SessionType.LECTURE:
            class_subj_th[(l.class_id, l.subject_code)] += l.weekly_hours
            total_th_hours += l.weekly_hours
        else:
            if l.batch_id:
                batch_prac_sessions[l.batch_id] += l.weekly_hours // 2
            total_pr_hours += l.weekly_hours

    for tid, req_hrs in teacher_weekly_req.items():
        t = teacher_map[tid]
        t.max_weekly_hours = max(t.max_weekly_hours, req_hrs)
        min_daily = math.ceil(req_hrs / num_days)
        t.max_daily_hours = max(t.max_daily_hours, min(usable_periods, max(5, min_daily)))

    for (_, scode), th_hrs in class_subj_th.items():
        subj = subject_map[scode]
        subj.max_daily_lectures = max(subj.max_daily_lectures, math.ceil(th_hrs / num_days))

    # Adjust class daily hours if needed
    class_th_req: dict[str, int] = defaultdict(int)
    class_max_batch_pr: dict[str, int] = defaultdict(int)
    for l in loads:
        if l.session_type == SessionType.LECTURE:
            class_th_req[l.class_id] += l.weekly_hours
        elif l.batch_id:
            class_max_batch_pr[l.class_id] = max(
                class_max_batch_pr[l.class_id],
                batch_prac_sessions[l.batch_id] * 2,
            )
    for cid, c in class_map.items():
        min_req = class_th_req[cid] + class_max_batch_pr[cid]
        c.max_daily_hours = max(c.max_daily_hours, min(usable_periods, math.ceil(min_req / num_days)))

    max_batch_pracs = max(batch_prac_sessions.values(), default=1)
    needed_pracs_per_day = max(
        base_problem.config.max_daily_practicals_per_batch,
        math.ceil(max_batch_pracs / num_days),
    )

    # Ensure sufficient generic classrooms and laboratories exist if demand exceeds current room supply
    break_set = {p for p in base_problem.config.break_periods if 0 <= p < base_problem.config.periods_per_day}
    per_classroom_cap = num_days * usable_periods
    per_lab_blocks_day = 0
    p = 0
    while p + 1 < base_problem.config.periods_per_day:
        if p not in break_set and (p + 1) not in break_set:
            per_lab_blocks_day += 1
            p += 2
        else:
            p += 1
    per_lab_cap = num_days * per_lab_blocks_day * 2

    max_cls_strength = max((c.strength for c in class_map.values()), default=60)
    max_bat_strength = max((b.strength for b in batch_map.values()), default=20)

    classroom_supply = sum(
        per_classroom_cap
        for r in rooms
        if r.room_type == RoomType.CLASSROOM and r.capacity >= max_cls_strength
    )
    lab_supply = sum(
        per_lab_cap
        for r in rooms
        if r.room_type == RoomType.LABORATORY and r.capacity >= max_bat_strength
    )

    extra_cr = 1
    while classroom_supply < total_th_hours and per_classroom_cap > 0:
        rid = f"CR-AUTO-{extra_cr}"
        rooms.append(
            Room(
                id=rid,
                name=f"Classroom Auto {extra_cr}",
                room_type=RoomType.CLASSROOM,
                capacity=max(75, max_cls_strength),
            )
        )
        classroom_supply += per_classroom_cap
        extra_cr += 1

    extra_lab = 1
    while lab_supply < total_pr_hours and per_lab_cap > 0:
        rid = f"LAB-AUTO-{extra_lab}"
        rooms.append(
            Room(
                id=rid,
                name=f"Laboratory Auto {extra_lab}",
                room_type=RoomType.LABORATORY,
                capacity=max(26, max_bat_strength),
            )
        )
        lab_supply += per_lab_cap
        extra_lab += 1

    # Ensure tag-specific room supply is also met if imported rows require specific room tags
    tag_demand_lec: dict[tuple[str, ...], int] = defaultdict(int)
    tag_demand_prac: dict[tuple[str, ...], int] = defaultdict(int)
    for l in loads:
        if l.required_room_tags:
            tkey = tuple(sorted(set(l.required_room_tags)))
            if l.session_type == SessionType.LECTURE:
                tag_demand_lec[tkey] += l.weekly_hours
            else:
                tag_demand_prac[tkey] += l.weekly_hours

    for tkey, hrs in tag_demand_lec.items():
        req_set = set(tkey)
        sup = sum(
            per_classroom_cap
            for r in rooms
            if r.room_type == RoomType.CLASSROOM
            and r.capacity >= max_cls_strength
            and req_set.issubset(set(r.tags))
        )
        while sup < hrs and per_classroom_cap > 0:
            rid = f"CR-TAG-{extra_cr}"
            rooms.append(
                Room(
                    id=rid,
                    name=f"Classroom ({', '.join(tkey)})",
                    room_type=RoomType.CLASSROOM,
                    capacity=max(75, max_cls_strength),
                    tags=list(tkey),
                )
            )
            sup += per_classroom_cap
            extra_cr += 1

    for tkey, hrs in tag_demand_prac.items():
        req_set = set(tkey)
        sup = sum(
            per_lab_cap
            for r in rooms
            if r.room_type == RoomType.LABORATORY
            and r.capacity >= max_bat_strength
            and req_set.issubset(set(r.tags))
        )
        while sup < hrs and per_lab_cap > 0:
            rid = f"LAB-TAG-{extra_lab}"
            rooms.append(
                Room(
                    id=rid,
                    name=f"Lab ({', '.join(tkey)})",
                    room_type=RoomType.LABORATORY,
                    capacity=max(26, max_bat_strength),
                    tags=list(tkey),
                )
            )
            sup += per_lab_cap
            extra_lab += 1

    updated_config = ScheduleConfig(
        days=list(base_problem.config.days),
        periods_per_day=base_problem.config.periods_per_day,
        period_labels=list(base_problem.config.period_labels),
        break_periods=list(base_problem.config.break_periods),
        max_daily_practicals_per_batch=needed_pracs_per_day,
        timeout_seconds=base_problem.config.timeout_seconds,
    )

    return TimetableProblem(
        config=updated_config,
        teachers=list(teacher_map.values()),
        rooms=rooms,
        classes=list(class_map.values()),
        batches=list(batch_map.values()),
        subjects=list(subject_map.values()),
        teaching_loads=loads,
    )
