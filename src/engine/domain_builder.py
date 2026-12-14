"""CSP formulation and unary pre-filtered domain builder."""

from __future__ import annotations

from array import array
from collections import defaultdict
from dataclasses import dataclass

from src.engine.occupancy import OccupancyState
from src.models import RoomType, SessionType, TimetableProblem


@dataclass(frozen=True, slots=True)
class CandidatePlacement:
    cand_id: int
    day: int
    start_period: int
    duration: int
    slot: int
    slot_mask: int
    teacher_idx: int
    room_idx: int
    batch_idx: int  # -1 for lectures


@dataclass(slots=True)
class CSPVariable:
    var_id: int
    load_id: str
    session_type: SessionType
    duration: int
    class_idx: int
    subject_idx: int
    batch_idx: int  # -1 for lectures
    is_fixed: bool
    symmetry_group_id: int
    symmetry_rank: int
    candidate_teacher_indices: tuple[int, ...]
    degree: int = 0


@dataclass(slots=True)
class CompiledProblem:
    problem: TimetableProblem
    num_days: int
    periods_per_day: int
    num_slots: int
    teachers: list
    rooms: list
    classes: list
    batches: list
    subjects: list
    teacher_id_to_idx: dict[str, int]
    room_id_to_idx: dict[str, int]
    class_id_to_idx: dict[str, int]
    batch_id_to_idx: dict[str, int]
    subject_code_to_idx: dict[str, int]
    class_batches: list[tuple[int, ...]]
    variables: list[CSPVariable]
    candidates: list[CandidatePlacement]
    var_candidates: list[tuple[int, ...]]
    neighbors: list[tuple[int, ...]]
    symmetry_groups: list[tuple[int, ...]]
    teacher_max_daily: array
    teacher_max_weekly: array
    class_max_daily: array
    subject_max_daily_lectures: array
    teacher_blocked_mask: list[int]
    room_blocked_mask: list[int]
    class_blocked_mask: list[int]
    break_slot_mask: int

    def create_initial_occupancy(self) -> OccupancyState:
        return OccupancyState(
            num_days=self.num_days,
            periods_per_day=self.periods_per_day,
            teacher_max_daily=self.teacher_max_daily,
            teacher_max_weekly=self.teacher_max_weekly,
            class_max_daily=self.class_max_daily,
            subject_max_daily_lectures=self.subject_max_daily_lectures,
            teacher_blocked_mask=self.teacher_blocked_mask,
            room_blocked_mask=self.room_blocked_mask,
            class_blocked_mask=self.class_blocked_mask,
            break_slot_mask=self.break_slot_mask,
            num_batches=len(self.batches),
            max_daily_practicals_per_batch=self.problem.config.max_daily_practicals_per_batch,
        )


def build_compiled_problem(problem: TimetableProblem) -> CompiledProblem:
    """Expand teaching loads into CSP variables and pre-filter unary-valid domains."""
    cfg = problem.config
    num_days = len(cfg.days)
    periods_per_day = cfg.periods_per_day
    num_slots = num_days * periods_per_day

    teachers = list(problem.teachers)
    rooms = list(problem.rooms)
    classes = list(problem.classes)
    batches = list(problem.batches)

    # Ensure every subject_code referenced in teaching_loads exists in subjects list
    subject_map = {s.code: s for s in problem.subjects}
    for load in problem.teaching_loads:
        if load.subject_code not in subject_map:
            from src.models import Subject

            subject_map[load.subject_code] = Subject(
                code=load.subject_code,
                name=load.subject_name or load.subject_code,
                max_daily_lectures=1,
            )
    subjects = list(subject_map.values())

    teacher_id_to_idx = {t.id: i for i, t in enumerate(teachers)}
    room_id_to_idx = {r.id: i for i, r in enumerate(rooms)}
    class_id_to_idx = {c.id: i for i, c in enumerate(classes)}
    batch_id_to_idx = {b.id: i for i, b in enumerate(batches)}
    subject_code_to_idx = {s.code: i for i, s in enumerate(subjects)}

    class_batches_list: list[list[int]] = [[] for _ in classes]
    for b_idx, b in enumerate(batches):
        if b.class_id in class_id_to_idx:
            class_batches_list[class_id_to_idx[b.class_id]].append(b_idx)
    class_batches = [tuple(lst) for lst in class_batches_list]

    break_periods_set = {p for p in cfg.break_periods if 0 <= p < periods_per_day}
    break_slot_mask = 0
    for d in range(num_days):
        for p in break_periods_set:
            break_slot_mask |= 1 << (d * periods_per_day + p)

    teacher_blocked_mask: list[int] = [0] * len(teachers)
    for t_idx, t in enumerate(teachers):
        m = 0
        for ts in t.blocked_slots:
            if 0 <= ts.day < num_days and 0 <= ts.period < periods_per_day:
                m |= 1 << (ts.day * periods_per_day + ts.period)
        teacher_blocked_mask[t_idx] = m

    room_blocked_mask: list[int] = [0] * len(rooms)
    for r_idx, r in enumerate(rooms):
        m = 0
        for ts in r.blocked_slots:
            if 0 <= ts.day < num_days and 0 <= ts.period < periods_per_day:
                m |= 1 << (ts.day * periods_per_day + ts.period)
        room_blocked_mask[r_idx] = m

    class_blocked_mask: list[int] = [0] * len(classes)
    for c_idx, c in enumerate(classes):
        m = 0
        for ts in c.blocked_slots:
            if 0 <= ts.day < num_days and 0 <= ts.period < periods_per_day:
                m |= 1 << (ts.day * periods_per_day + ts.period)
        class_blocked_mask[c_idx] = m

    teacher_max_daily = array("i", [t.max_daily_hours for t in teachers])
    teacher_max_weekly = array("i", [t.max_weekly_hours for t in teachers])
    class_max_daily = array("i", [c.max_daily_hours for c in classes])
    subject_max_daily_lectures = array("i", [s.max_daily_lectures for s in subjects])

    # Expand loads into variables and group identical non-fixed weekly sessions for symmetry breaking
    variables: list[CSPVariable] = []
    candidates: list[CandidatePlacement] = []
    var_candidates: list[tuple[int, ...]] = []
    sym_buckets: dict[tuple[object, ...], list[int]] = defaultdict(list)

    # Deduplicate CandidatePlacement tuples in a pool
    cand_pool_map: dict[tuple[int, int, int, int, int, int], int] = {}

    def intern_candidate(
        day: int,
        start_period: int,
        duration: int,
        teacher_idx: int,
        room_idx: int,
        batch_idx: int,
    ) -> int:
        key = (day, start_period, duration, teacher_idx, room_idx, batch_idx)
        existing = cand_pool_map.get(key)
        if existing is not None:
            return existing
        slot = day * periods_per_day + start_period
        slot_mask = (1 << slot) if duration == 1 else ((1 << slot) | (1 << (slot + 1)))
        cid = len(candidates)
        candidates.append(
            CandidatePlacement(
                cand_id=cid,
                day=day,
                start_period=start_period,
                duration=duration,
                slot=slot,
                slot_mask=slot_mask,
                teacher_idx=teacher_idx,
                room_idx=room_idx,
                batch_idx=batch_idx,
            )
        )
        cand_pool_map[key] = cid
        return cid

    for load in problem.teaching_loads:
        if load.class_id not in class_id_to_idx or load.subject_code not in subject_code_to_idx:
            continue
        class_idx = class_id_to_idx[load.class_id]
        subject_idx = subject_code_to_idx[load.subject_code]
        cls_obj = classes[class_idx]

        duration = 2 if load.session_type == SessionType.PRACTICAL else 1
        session_count = load.weekly_hours // duration
        batch_idx = -1
        required_capacity = cls_obj.strength
        if load.session_type == SessionType.PRACTICAL:
            if not load.batch_id or load.batch_id not in batch_id_to_idx:
                continue
            batch_idx = batch_id_to_idx[load.batch_id]
            required_capacity = batches[batch_idx].strength

        raw_teacher_ids = list(load.candidate_teacher_ids) if load.candidate_teacher_ids else [load.teacher_id]
        if load.fixed_slot and load.fixed_slot.teacher_id:
            raw_teacher_ids = [load.fixed_slot.teacher_id]
        teacher_indices = tuple(
            teacher_id_to_idx[tid] for tid in dict.fromkeys(raw_teacher_ids) if tid in teacher_id_to_idx
        )

        # Pre-filter compatible rooms by room_type, capacity, tags, and fixed_slot
        required_room_type = RoomType.LABORATORY if load.session_type == SessionType.PRACTICAL else RoomType.CLASSROOM
        req_tags = set(load.required_room_tags)
        eligible_rooms: list[int] = []
        for r_idx, room in enumerate(rooms):
            if load.fixed_slot and load.fixed_slot.room_id and room.id != load.fixed_slot.room_id:
                continue
            if room.room_type != required_room_type:
                continue
            if room.capacity < required_capacity:
                continue
            if req_tags and not req_tags.issubset(set(room.tags)):
                continue
            eligible_rooms.append(r_idx)

        # Pre-filter valid (day, start_period) pairs for this load
        valid_cands_for_load: list[int] = []
        for d in range(num_days):
            if load.fixed_slot is not None and d != load.fixed_slot.day:
                continue
            max_start = periods_per_day - duration
            for p in range(max_start + 1):
                if load.fixed_slot is not None and p != load.fixed_slot.start_period:
                    continue
                if duration == 1:
                    if p in break_periods_set:
                        continue
                    slot = d * periods_per_day + p
                    slot_mask = 1 << slot
                else:
                    if p in break_periods_set or (p + 1) in break_periods_set:
                        continue
                    slot = d * periods_per_day + p
                    slot_mask = (1 << slot) | (1 << (slot + 1))

                if (class_blocked_mask[class_idx] & slot_mask) != 0:
                    continue

                for t_idx in teacher_indices:
                    if (teacher_blocked_mask[t_idx] & slot_mask) != 0:
                        continue
                    for r_idx in eligible_rooms:
                        if (room_blocked_mask[r_idx] & slot_mask) != 0:
                            continue
                        cid = intern_candidate(d, p, duration, t_idx, r_idx, batch_idx)
                        valid_cands_for_load.append(cid)

        cand_tuple = tuple(valid_cands_for_load)
        is_fixed = load.is_fixed or (load.fixed_slot is not None)

        for _ in range(session_count):
            vid = len(variables)
            if is_fixed:
                sym_key: tuple[object, ...] = ("FIXED", vid)
            else:
                sym_key = (
                    "SYM",
                    class_idx,
                    subject_idx,
                    batch_idx,
                    load.session_type.value,
                    duration,
                    teacher_indices,
                    tuple(eligible_rooms),
                )
            sym_bucket = sym_buckets[sym_key]
            rank = len(sym_bucket)
            sym_bucket.append(vid)

            variables.append(
                CSPVariable(
                    var_id=vid,
                    load_id=load.id,
                    session_type=load.session_type,
                    duration=duration,
                    class_idx=class_idx,
                    subject_idx=subject_idx,
                    batch_idx=batch_idx,
                    is_fixed=is_fixed,
                    symmetry_group_id=-1,
                    symmetry_rank=rank,
                    candidate_teacher_indices=teacher_indices,
                )
            )
            var_candidates.append(cand_tuple)

    symmetry_groups: list[tuple[int, ...]] = []
    for group_vars in sym_buckets.values():
        gid = len(symmetry_groups)
        symmetry_groups.append(tuple(group_vars))
        for r, vid in enumerate(group_vars):
            variables[vid].symmetry_group_id = gid
            variables[vid].symmetry_rank = r

    # Build constraint adjacency graph
    # Two variables conflict/interact if they share:
    # - any candidate teacher
    # - any candidate room
    # - same class_idx (lecture-lecture, lecture-practical, practical-practical alignment & daily cap)
    # - same symmetry_group_id
    teacher_to_vars: dict[int, set[int]] = defaultdict(set)
    room_to_vars: dict[int, set[int]] = defaultdict(set)
    class_to_vars: dict[int, set[int]] = defaultdict(set)

    for vid, v in enumerate(variables):
        class_to_vars[v.class_idx].add(vid)
        for t_idx in v.candidate_teacher_indices:
            teacher_to_vars[t_idx].add(vid)
        seen_rooms: set[int] = set()
        for cid in var_candidates[vid]:
            seen_rooms.add(candidates[cid].room_idx)
        for r_idx in seen_rooms:
            room_to_vars[r_idx].add(vid)

    neighbors: list[tuple[int, ...]] = []
    for vid, v in enumerate(variables):
        nbrs: set[int] = set(class_to_vars[v.class_idx])
        for t_idx in v.candidate_teacher_indices:
            nbrs.update(teacher_to_vars[t_idx])
        seen_rooms_v: set[int] = set()
        for cid in var_candidates[vid]:
            seen_rooms_v.add(candidates[cid].room_idx)
        for r_idx in seen_rooms_v:
            nbrs.update(room_to_vars[r_idx])
        nbrs.update(symmetry_groups[v.symmetry_group_id])
        nbrs.discard(vid)
        sorted_nbrs = tuple(sorted(nbrs))
        neighbors.append(sorted_nbrs)
        v.degree = len(sorted_nbrs)

    return CompiledProblem(
        problem=problem,
        num_days=num_days,
        periods_per_day=periods_per_day,
        num_slots=num_slots,
        teachers=teachers,
        rooms=rooms,
        classes=classes,
        batches=batches,
        subjects=subjects,
        teacher_id_to_idx=teacher_id_to_idx,
        room_id_to_idx=room_id_to_idx,
        class_id_to_idx=class_id_to_idx,
        batch_id_to_idx=batch_id_to_idx,
        subject_code_to_idx=subject_code_to_idx,
        class_batches=class_batches,
        variables=variables,
        candidates=candidates,
        var_candidates=var_candidates,
        neighbors=neighbors,
        symmetry_groups=symmetry_groups,
        teacher_max_daily=teacher_max_daily,
        teacher_max_weekly=teacher_max_weekly,
        class_max_daily=class_max_daily,
        subject_max_daily_lectures=subject_max_daily_lectures,
        teacher_blocked_mask=teacher_blocked_mask,
        room_blocked_mask=room_blocked_mask,
        class_blocked_mask=class_blocked_mask,
        break_slot_mask=break_slot_mask,
    )
