"""Pre-generation feasibility analyzer and independent post-solve 20-constraint verifier."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import TYPE_CHECKING, Optional

from src.models import (
    HARD_CONSTRAINTS,
    ConstraintCheckResult,
    FeasibilityIssue,
    FeasibilityReport,
    RoomType,
    ScheduledSession,
    SessionType,
    TimetableProblem,
    VerificationReport,
)

if TYPE_CHECKING:
    from src.engine.domain_builder import CompiledProblem


def check_pre_solve_feasibility(
    problem: TimetableProblem,
    compiled: Optional["CompiledProblem"] = None,
) -> FeasibilityReport:
    """Validate input integrity, fixed activities, and supply vs. demand before search starts."""
    from src.engine.domain_builder import build_compiled_problem

    issues: list[FeasibilityIssue] = []
    cfg = problem.config
    num_days = len(cfg.days)
    periods_per_day = cfg.periods_per_day
    break_set = {p for p in cfg.break_periods if 0 <= p < periods_per_day}
    usable_periods_per_day = periods_per_day - len(break_set)

    teacher_map = {t.id: t for t in problem.teachers}
    room_map = {r.id: r for r in problem.rooms}
    class_map = {c.id: c for c in problem.classes}
    batch_map = {b.id: b for b in problem.batches}
    subject_map = {s.code: s for s in problem.subjects}

    # 1. Reference integrity checks
    for b in problem.batches:
        if b.class_id not in class_map:
            issues.append(
                FeasibilityIssue(
                    severity="ERROR",
                    constraint_code="HC01",
                    entity=b.id,
                    message=f"Batch '{b.id}' references unknown class_id '{b.class_id}'.",
                )
            )

    for load in problem.teaching_loads:
        if load.class_id not in class_map:
            issues.append(
                FeasibilityIssue(
                    severity="ERROR",
                    constraint_code="HC01",
                    entity=load.id,
                    message=f"Teaching load '{load.id}' references unknown class_id '{load.class_id}'.",
                )
            )
        t_ids = load.candidate_teacher_ids or [load.teacher_id]
        if not any(tid in teacher_map for tid in t_ids):
            issues.append(
                FeasibilityIssue(
                    severity="ERROR",
                    constraint_code="HC04",
                    entity=load.id,
                    message=f"Teaching load '{load.id}' has no valid teacher in {t_ids}.",
                )
            )
        if load.session_type == SessionType.PRACTICAL:
            if not load.batch_id or load.batch_id not in batch_map:
                issues.append(
                    FeasibilityIssue(
                        severity="ERROR",
                        constraint_code="HC13",
                        entity=load.id,
                        message=f"Practical load '{load.id}' references unknown batch_id '{load.batch_id}'.",
                    )
                )
            elif batch_map[load.batch_id].class_id != load.class_id:
                issues.append(
                    FeasibilityIssue(
                        severity="ERROR",
                        constraint_code="HC13",
                        entity=load.id,
                        message=f"Batch '{load.batch_id}' does not belong to class '{load.class_id}'.",
                    )
                )

        if load.fixed_slot is not None:
            fs = load.fixed_slot
            dur = 2 if load.session_type == SessionType.PRACTICAL else 1
            if fs.day < 0 or fs.day >= num_days or fs.start_period < 0 or fs.start_period + dur > periods_per_day:
                issues.append(
                    FeasibilityIssue(
                        severity="ERROR",
                        constraint_code="HC17",
                        entity=load.id,
                        message=f"Fixed slot ({fs.day}, {fs.start_period}) is out of schedule bounds.",
                    )
                )
            elif any((fs.start_period + k) in break_set for k in range(dur)):
                issues.append(
                    FeasibilityIssue(
                        severity="ERROR",
                        constraint_code="HC03",
                        entity=load.id,
                        message=f"Fixed slot ({fs.day}, {fs.start_period}) overlaps a break period.",
                    )
                )
            if fs.room_id and fs.room_id not in room_map:
                issues.append(
                    FeasibilityIssue(
                        severity="ERROR",
                        constraint_code="HC17",
                        entity=load.id,
                        message=f"Fixed slot room '{fs.room_id}' does not exist.",
                    )
                )

    # 2. Fixed activity mutual conflicts
    fixed_loads = [l for l in problem.teaching_loads if l.fixed_slot is not None]
    fixed_teacher_slots: dict[tuple[str, int, int], str] = {}
    fixed_room_slots: dict[tuple[str, int, int], str] = {}
    fixed_class_lec_slots: dict[tuple[str, int, int], str] = {}
    fixed_batch_slots: dict[tuple[str, int, int], str] = {}

    for fl in fixed_loads:
        fs = fl.fixed_slot
        assert fs is not None
        dur = 2 if fl.session_type == SessionType.PRACTICAL else 1
        tid = fs.teacher_id or fl.teacher_id
        for offset in range(dur):
            p = fs.start_period + offset
            t_key = (tid, fs.day, p)
            if t_key in fixed_teacher_slots:
                issues.append(
                    FeasibilityIssue(
                        severity="ERROR",
                        constraint_code="HC04",
                        entity=fl.id,
                        message=f"Fixed activity '{fl.id}' collides with '{fixed_teacher_slots[t_key]}' on teacher '{tid}'.",
                    )
                )
            fixed_teacher_slots[t_key] = fl.id

            if fs.room_id:
                r_key = (fs.room_id, fs.day, p)
                if r_key in fixed_room_slots:
                    issues.append(
                        FeasibilityIssue(
                            severity="ERROR",
                            constraint_code="HC08",
                            entity=fl.id,
                            message=f"Fixed activity '{fl.id}' collides with '{fixed_room_slots[r_key]}' on room '{fs.room_id}'.",
                        )
                    )
                fixed_room_slots[r_key] = fl.id

            if fl.session_type == SessionType.LECTURE:
                c_key = (fl.class_id, fs.day, p)
                if c_key in fixed_class_lec_slots:
                    issues.append(
                        FeasibilityIssue(
                            severity="ERROR",
                            constraint_code="HC12",
                            entity=fl.id,
                            message=f"Fixed lecture '{fl.id}' collides with '{fixed_class_lec_slots[c_key]}' for class '{fl.class_id}'.",
                        )
                    )
                fixed_class_lec_slots[c_key] = fl.id
            elif fl.batch_id:
                b_key = (fl.batch_id, fs.day, p)
                if b_key in fixed_batch_slots:
                    issues.append(
                        FeasibilityIssue(
                            severity="ERROR",
                            constraint_code="HC13",
                            entity=fl.id,
                            message=f"Fixed practical '{fl.id}' collides with '{fixed_batch_slots[b_key]}' for batch '{fl.batch_id}'.",
                        )
                    )
                fixed_batch_slots[b_key] = fl.id

    # 3. Supply vs demand checks: Teachers, Classes, Batches, Classrooms, Laboratories
    teacher_demand: dict[str, int] = defaultdict(int)
    class_lecture_demand: dict[str, int] = defaultdict(int)
    batch_practical_demand: dict[str, int] = defaultdict(int)
    class_subject_lecture_demand: dict[tuple[str, str], int] = defaultdict(int)

    total_lecture_hours = 0
    total_practical_hours = 0

    for load in problem.teaching_loads:
        if not load.candidate_teacher_ids or len(load.candidate_teacher_ids) == 1:
            tid = load.candidate_teacher_ids[0] if load.candidate_teacher_ids else load.teacher_id
            teacher_demand[tid] += load.weekly_hours
        if load.session_type == SessionType.LECTURE:
            class_lecture_demand[load.class_id] += load.weekly_hours
            class_subject_lecture_demand[(load.class_id, load.subject_code)] += load.weekly_hours
            total_lecture_hours += load.weekly_hours
        else:
            if load.batch_id:
                batch_practical_demand[load.batch_id] += load.weekly_hours
            total_practical_hours += load.weekly_hours

    for tid, req_hrs in teacher_demand.items():
        teacher = teacher_map.get(tid)
        if not teacher:
            continue
        blocked_count = sum(
            1
            for ts in teacher.blocked_slots
            if 0 <= ts.day < num_days and 0 <= ts.period < periods_per_day and ts.period not in break_set
        )
        usable_teacher_slots = min(
            teacher.max_weekly_hours,
            num_days * teacher.max_daily_hours,
            num_days * usable_periods_per_day - blocked_count,
        )
        if req_hrs > usable_teacher_slots:
            issues.append(
                FeasibilityIssue(
                    severity="ERROR",
                    constraint_code="HC07",
                    entity=tid,
                    message=f"Teacher '{teacher.name}' assigned {req_hrs}h/week exceeds usable capacity ({usable_teacher_slots}h).",
                )
            )

    for cid, cls_obj in class_map.items():
        lec_hrs = class_lecture_demand.get(cid, 0)
        cls_batches = [b for b in problem.batches if b.class_id == cid]
        max_batch_prac_hrs = max((batch_practical_demand.get(b.id, 0) for b in cls_batches), default=0)
        min_class_hrs = lec_hrs + max_batch_prac_hrs
        blocked_count = sum(
            1
            for ts in cls_obj.blocked_slots
            if 0 <= ts.day < num_days and 0 <= ts.period < periods_per_day and ts.period not in break_set
        )
        usable_class_slots = min(
            num_days * cls_obj.max_daily_hours,
            num_days * usable_periods_per_day - blocked_count,
        )
        if min_class_hrs > usable_class_slots:
            issues.append(
                FeasibilityIssue(
                    severity="ERROR",
                    constraint_code="HC20",
                    entity=cid,
                    message=f"Class '{cid}' needs at least {min_class_hrs}h ({lec_hrs}h lec + {max_batch_prac_hrs}h lab) but has only {usable_class_slots}h usable slots.",
                )
            )

    for (cid, scode), hrs in class_subject_lecture_demand.items():
        subj = subject_map.get(scode)
        max_daily = subj.max_daily_lectures if subj else 1
        if hrs > num_days * max_daily:
            issues.append(
                FeasibilityIssue(
                    severity="ERROR",
                    constraint_code="HC18",
                    entity=f"{cid}:{scode}",
                    message=f"Class '{cid}' subject '{scode}' requires {hrs} lectures/week, exceeding max {num_days * max_daily} ({max_daily}/day * {num_days} days).",
                )
            )

    # Classroom & laboratory slot supply
    classroom_supply = 0
    lab_2hr_slot_supply = 0
    for room in problem.rooms:
        blocked = {(ts.day, ts.period) for ts in room.blocked_slots}
        if room.room_type == RoomType.CLASSROOM:
            for d in range(num_days):
                for p in range(periods_per_day):
                    if p not in break_set and (d, p) not in blocked:
                        classroom_supply += 1
        else:
            # Maximum non-overlapping 2-hour lab blocks per room
            for d in range(num_days):
                p = 0
                while p + 1 < periods_per_day:
                    if p not in break_set and (p + 1) not in break_set and (d, p) not in blocked and (d, p + 1) not in blocked:
                        lab_2hr_slot_supply += 2
                        p += 2
                    else:
                        p += 1

    if total_lecture_hours > classroom_supply:
        issues.append(
            FeasibilityIssue(
                severity="ERROR",
                constraint_code="HC09",
                entity="Classrooms",
                message=f"Total lecture demand ({total_lecture_hours}h) exceeds classroom slot supply ({classroom_supply}h).",
            )
        )
    if total_practical_hours > lab_2hr_slot_supply:
        issues.append(
            FeasibilityIssue(
                severity="ERROR",
                constraint_code="HC09",
                entity="Laboratories",
                message=f"Total practical demand ({total_practical_hours}h) exceeds 2-hour laboratory supply ({lab_2hr_slot_supply}h).",
            )
        )

    # 4. Compiled unary domain check
    comp = compiled if compiled is not None else build_compiled_problem(problem)
    empty_vars = [v.load_id for vid, v in enumerate(comp.variables) if len(comp.var_candidates[vid]) == 0]
    if empty_vars:
        sample = ", ".join(sorted(set(empty_vars))[:5])
        issues.append(
            FeasibilityIssue(
                severity="ERROR",
                constraint_code="HC09",
                entity=sample,
                message=f"No compatible room/slot/teacher candidates found for teaching load(s): {sample}.",
            )
        )

    return FeasibilityReport(
        is_feasible=len(issues) == 0,
        issues=issues,
        summary={
            "classes": len(problem.classes),
            "batches": len(problem.batches),
            "teachers": len(problem.teachers),
            "classrooms": sum(1 for r in problem.rooms if r.room_type == RoomType.CLASSROOM),
            "laboratories": sum(1 for r in problem.rooms if r.room_type == RoomType.LABORATORY),
            "total_lecture_hours": total_lecture_hours,
            "classroom_supply_hours": classroom_supply,
            "total_practical_hours": total_practical_hours,
            "lab_supply_hours": lab_2hr_slot_supply,
            "csp_variables": len(comp.variables),
        },
    )


def verify_schedule(
    problem: TimetableProblem,
    sessions: list[ScheduledSession],
) -> VerificationReport:
    """Independently verify all 20 hard constraints (HC01..HC20) on a completed schedule."""
    cfg = problem.config
    num_days = len(cfg.days)
    periods_per_day = cfg.periods_per_day
    break_set = {p for p in cfg.break_periods if 0 <= p < periods_per_day}

    teacher_map = {t.id: t for t in problem.teachers}
    room_map = {r.id: r for r in problem.rooms}
    class_map = {c.id: c for c in problem.classes}
    batch_map = {b.id: b for b in problem.batches}
    subject_map = {s.code: s for s in problem.subjects}
    load_map = {l.id: l for l in problem.teaching_loads}

    violations: dict[str, list[str]] = {hc.code: [] for hc in HARD_CONSTRAINTS}

    # HC01: Complete session coverage
    expected_counts: dict[str, int] = {}
    for l in problem.teaching_loads:
        dur = 2 if l.session_type == SessionType.PRACTICAL else 1
        expected_counts[l.id] = l.weekly_hours // dur

    actual_counts: dict[str, int] = defaultdict(int)
    for s in sessions:
        actual_counts[s.load_id] += 1

    for lid, exp in expected_counts.items():
        act = actual_counts.get(lid, 0)
        if act != exp:
            violations["HC01"].append(f"Load '{lid}' expected {exp} sessions, found {act}.")

    for lid in actual_counts:
        if lid not in expected_counts:
            violations["HC01"].append(f"Unexpected session for unknown load '{lid}'.")

    # Trackers for independent checks
    teacher_slots: dict[tuple[str, int, int], ScheduledSession] = {}
    teacher_daily_hours: dict[tuple[str, int], int] = defaultdict(int)
    teacher_weekly_hours: dict[str, int] = defaultdict(int)
    room_slots: dict[tuple[str, int, int], ScheduledSession] = {}
    class_lec_slots: dict[tuple[str, int, int], ScheduledSession] = {}
    class_batch_slots: dict[tuple[str, int, int], list[ScheduledSession]] = defaultdict(list)
    batch_slots: dict[tuple[str, int, int], ScheduledSession] = {}
    class_prac_windows: dict[tuple[str, int], set[tuple[int, int]]] = defaultdict(set)
    class_subj_daily_lec: dict[tuple[str, str, int], int] = defaultdict(int)
    batch_subj_daily_prac: dict[tuple[str, str, int], int] = defaultdict(int)
    batch_daily_prac_count: dict[tuple[str, int], int] = defaultdict(int)
    class_active_periods: dict[tuple[str, int], set[int]] = defaultdict(set)

    for s in sessions:
        # HC02: Valid day & period bounds
        expected_dur = 2 if s.session_type == SessionType.PRACTICAL else 1
        if (
            s.day < 0
            or s.day >= num_days
            or s.start_period < 0
            or s.duration != expected_dur
            or s.start_period + s.duration > periods_per_day
        ):
            violations["HC02"].append(
                f"Session {s.load_id} ({s.class_id}) has invalid bounds day={s.day}, start={s.start_period}, dur={s.duration}."
            )
            continue

        # HC15: Contiguous practical block
        if s.session_type == SessionType.PRACTICAL and s.duration != 2:
            violations["HC15"].append(f"Practical {s.load_id} duration is {s.duration}, expected 2.")

        # HC03: Break / lunch non-overlap
        for offset in range(s.duration):
            p = s.start_period + offset
            if p in break_set:
                violations["HC03"].append(
                    f"Session {s.load_id} ({s.class_id}) occupies break period {p} on day {s.day}."
                )

        # HC04, HC05, HC06, HC07: Teacher constraints
        teacher = teacher_map.get(s.teacher_id)
        if teacher is None:
            violations["HC04"].append(f"Unknown teacher '{s.teacher_id}' in session {s.load_id}.")
        else:
            t_blocked = {(ts.day, ts.period) for ts in teacher.blocked_slots}
            teacher_daily_hours[(s.teacher_id, s.day)] += s.duration
            teacher_weekly_hours[s.teacher_id] += s.duration
            for offset in range(s.duration):
                p = s.start_period + offset
                if (s.day, p) in t_blocked:
                    violations["HC05"].append(
                        f"Teacher '{s.teacher_id}' scheduled during blocked slot ({s.day}, {p}) for {s.load_id}."
                    )
                t_key = (s.teacher_id, s.day, p)
                if t_key in teacher_slots:
                    violations["HC04"].append(
                        f"Teacher '{s.teacher_id}' double-booked at ({s.day}, {p}): {teacher_slots[t_key].load_id} & {s.load_id}."
                    )
                else:
                    teacher_slots[t_key] = s

        # HC08, HC09, HC10, HC11: Room constraints
        room = room_map.get(s.room_id)
        if room is None:
            violations["HC08"].append(f"Unknown room '{s.room_id}' in session {s.load_id}.")
        else:
            expected_rt = RoomType.LABORATORY if s.session_type == SessionType.PRACTICAL else RoomType.CLASSROOM
            if room.room_type != expected_rt:
                violations["HC09"].append(
                    f"Session {s.load_id} ({s.session_type.value}) placed in {room.room_type.value} '{room.id}'."
                )
            req_cap = (
                batch_map[s.batch_id].strength
                if s.session_type == SessionType.PRACTICAL and s.batch_id in batch_map
                else (class_map[s.class_id].strength if s.class_id in class_map else 0)
            )
            if room.capacity < req_cap:
                violations["HC10"].append(
                    f"Room '{room.id}' capacity ({room.capacity}) < required ({req_cap}) for {s.load_id}."
                )
            r_blocked = {(ts.day, ts.period) for ts in room.blocked_slots}
            for offset in range(s.duration):
                p = s.start_period + offset
                if (s.day, p) in r_blocked:
                    violations["HC11"].append(
                        f"Room '{room.id}' used during blocked slot ({s.day}, {p}) for {s.load_id}."
                    )
                r_key = (s.room_id, s.day, p)
                if r_key in room_slots:
                    violations["HC08"].append(
                        f"Room '{room.id}' double-booked at ({s.day}, {p}): {room_slots[r_key].load_id} & {s.load_id}."
                    )
                else:
                    room_slots[r_key] = s

        # HC16: Class blocked slots
        cls_obj = class_map.get(s.class_id)
        if cls_obj is not None:
            c_blocked = {(ts.day, ts.period) for ts in cls_obj.blocked_slots}
            for offset in range(s.duration):
                p = s.start_period + offset
                if (s.day, p) in c_blocked:
                    violations["HC16"].append(
                        f"Class '{s.class_id}' scheduled in blocked slot ({s.day}, {p}) for {s.load_id}."
                    )

        # HC12, HC13, HC14, HC18, HC19, HC20
        for offset in range(s.duration):
            p = s.start_period + offset
            class_active_periods[(s.class_id, s.day)].add(p)

        if s.session_type == SessionType.LECTURE:
            c_key = (s.class_id, s.day, s.start_period)
            if c_key in class_lec_slots:
                violations["HC12"].append(
                    f"Class '{s.class_id}' has overlapping lectures at ({s.day}, {s.start_period})."
                )
            else:
                class_lec_slots[c_key] = s
            class_subj_daily_lec[(s.class_id, s.subject_code, s.day)] += 1
        else:
            if not s.batch_id or s.batch_id not in batch_map:
                violations["HC13"].append(f"Practical {s.load_id} missing valid batch_id '{s.batch_id}'.")
            else:
                for offset in range(s.duration):
                    p = s.start_period + offset
                    b_key = (s.batch_id, s.day, p)
                    if b_key in batch_slots:
                        violations["HC13"].append(
                            f"Batch '{s.batch_id}' double-booked at ({s.day}, {p})."
                        )
                    else:
                        batch_slots[b_key] = s
                    class_batch_slots[(s.class_id, s.day, p)].append(s)

                class_prac_windows[(s.class_id, s.day)].add((s.start_period, s.start_period + s.duration - 1))
                batch_subj_daily_prac[(s.batch_id, s.subject_code, s.day)] += 1
                batch_daily_prac_count[(s.batch_id, s.day)] += 1

        # HC17: Fixed activity pinning
        load = load_map.get(s.load_id)
        if load and load.fixed_slot is not None:
            fs = load.fixed_slot
            if s.day != fs.day or s.start_period != fs.start_period:
                violations["HC17"].append(
                    f"Fixed activity '{s.load_id}' placed at ({s.day}, {s.start_period}), expected ({fs.day}, {fs.start_period})."
                )
            if fs.room_id and s.room_id != fs.room_id:
                violations["HC17"].append(
                    f"Fixed activity '{s.load_id}' placed in room '{s.room_id}', expected '{fs.room_id}'."
                )
            if fs.teacher_id and s.teacher_id != fs.teacher_id:
                violations["HC17"].append(
                    f"Fixed activity '{s.load_id}' assigned teacher '{s.teacher_id}', expected '{fs.teacher_id}'."
                )

    # Cross-check HC12 lecture vs batch practical overlap
    for (cid, d, p), lec_sess in class_lec_slots.items():
        if (cid, d, p) in class_batch_slots:
            violations["HC12"].append(
                f"Class '{cid}' lecture '{lec_sess.load_id}' overlaps batch practical at ({d}, {p})."
            )

    # HC14: Parallel batch practical windows for same class must not partially stagger
    for (cid, d), windows in class_prac_windows.items():
        win_list = sorted(windows)
        for i in range(len(win_list)):
            for j in range(i + 1, len(win_list)):
                a0, a1 = win_list[i]
                b0, b1 = win_list[j]
                if not (a1 < b0 or b1 < a0):
                    violations["HC14"].append(
                        f"Class '{cid}' day {d} has staggered practical windows [{a0},{a1}] and [{b0},{b1}]."
                    )

    # HC06 & HC07: Teacher daily & weekly hours
    for (tid, d), hrs in teacher_daily_hours.items():
        t_obj = teacher_map.get(tid)
        if t_obj and hrs > t_obj.max_daily_hours:
            violations["HC06"].append(
                f"Teacher '{tid}' has {hrs}h on day {d}, exceeding max_daily_hours ({t_obj.max_daily_hours})."
            )
    for tid, hrs in teacher_weekly_hours.items():
        t_obj = teacher_map.get(tid)
        if t_obj and hrs > t_obj.max_weekly_hours:
            violations["HC07"].append(
                f"Teacher '{tid}' has {hrs}h weekly, exceeding max_weekly_hours ({t_obj.max_weekly_hours})."
            )

    # HC18: Daily subject lecture cap
    for (cid, scode, d), cnt in class_subj_daily_lec.items():
        subj = subject_map.get(scode)
        max_lec = subj.max_daily_lectures if subj else 1
        if cnt > max_lec:
            violations["HC18"].append(
                f"Class '{cid}' subject '{scode}' has {cnt} lectures on day {d}, exceeding cap ({max_lec})."
            )

    # HC19: Batch daily subject practical uniqueness & daily practical bound
    for (bid, scode, d), cnt in batch_subj_daily_prac.items():
        if cnt > 1:
            violations["HC19"].append(
                f"Batch '{bid}' has {cnt} practicals of subject '{scode}' on day {d}."
            )
    for (bid, d), cnt in batch_daily_prac_count.items():
        if cnt > cfg.max_daily_practicals_per_batch:
            violations["HC19"].append(
                f"Batch '{bid}' has {cnt} practicals on day {d}, exceeding cap ({cfg.max_daily_practicals_per_batch})."
            )

    # HC20: Class daily workload bounds
    for (cid, d), periods_set in class_active_periods.items():
        cls_obj = class_map.get(cid)
        if cls_obj and len(periods_set) > cls_obj.max_daily_hours:
            violations["HC20"].append(
                f"Class '{cid}' has {len(periods_set)} active hours on day {d}, exceeding max_daily_hours ({cls_obj.max_daily_hours})."
            )

    results: list[ConstraintCheckResult] = []
    passed_count = 0
    for hc in HARD_CONSTRAINTS:
        v_list = violations[hc.code]
        passed = len(v_list) == 0
        if passed:
            passed_count += 1
        results.append(
            ConstraintCheckResult(
                code=hc.code,
                name=hc.name,
                passed=passed,
                violations=v_list,
            )
        )

    return VerificationReport(
        is_feasible=(passed_count == len(HARD_CONSTRAINTS)),
        total_constraints=len(HARD_CONSTRAINTS),
        passed_count=passed_count,
        failed_count=len(HARD_CONSTRAINTS) - passed_count,
        results=results,
    )
