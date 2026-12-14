"""Deterministic CSP Backtracking Solver with MRV, LCV, Forward Checking, Pigeonhole Lookahead, Symmetry Breaking, and Failure Caching."""

from __future__ import annotations

import math
import threading
import time
from array import array
from typing import Optional

from src.engine.domain_builder import CandidatePlacement, CompiledProblem, CSPVariable, build_compiled_problem
from src.engine.domain_store import DomainStore
from src.engine.occupancy import OccupancyState
from src.engine.undo_trail import UndoTrail
from src.engine.verifier import check_pre_solve_feasibility, verify_schedule
from src.models import (
    RoomType,
    ScheduledSession,
    SessionType,
    SolverMetrics,
    SolverStatus,
    TimetableProblem,
    TimetableResult,
)

_SEARCH_SOLVED = 1
_SEARCH_UNSAT = 2
_SEARCH_TIMEOUT = 3
_SEARCH_CANCELLED = 4


class TimetableSolver:
    """Deterministic CSP scheduler implementing all 9 core algorithmic components."""

    def __init__(
        self,
        problem: TimetableProblem,
        cancel_event: Optional[threading.Event] = None,
        max_cache_size: int = 150_000,
    ) -> None:
        self.problem = problem
        self.cancel_event = cancel_event
        self.max_cache_size = max_cache_size
        self.compiled: CompiledProblem = build_compiled_problem(problem)
        self._class_var_ids: list[tuple[int, ...]] = [
            tuple(v.var_id for v in self.compiled.variables if v.class_idx == c_idx)
            for c_idx in range(len(self.compiled.classes))
        ]
        self._sole_teacher_var_ids: list[tuple[int, ...]] = [
            tuple(
                v.var_id
                for v in self.compiled.variables
                if v.candidate_teacher_indices == (t_idx,)
            )
            for t_idx in range(len(self.compiled.teachers))
        ]
        self._lab_room_indices: tuple[int, ...] = tuple(
            r_idx
            for r_idx, room in enumerate(self.compiled.rooms)
            if room.room_type == RoomType.LABORATORY
        )
        all_req_tags = {
            tag
            for load in self.problem.teaching_loads
            for tag in load.required_room_tags
        }
        self._room_active_tag_sig: list[tuple[str, ...]] = [
            tuple(sorted(tag for tag in room.tags if tag in all_req_tags))
            for room in self.compiled.rooms
        ]
        self.metrics = SolverMetrics(
            variables_count=len(self.compiled.variables),
            total_initial_candidates=sum(len(vc) for vc in self.compiled.var_candidates),
        )

    def solve(self) -> TimetableResult:
        start_time = time.perf_counter()
        feasibility = check_pre_solve_feasibility(self.problem, compiled=self.compiled)
        if not feasibility.is_feasible:
            self.metrics.elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
            return TimetableResult(
                status=SolverStatus.INFEASIBLE,
                message="Pre-generation feasibility check failed.",
                sessions=[],
                feasibility=feasibility,
                verification=None,
                metrics=self.metrics,
            )

        comp = self.compiled
        num_vars = len(comp.variables)
        if num_vars == 0:
            verification = verify_schedule(self.problem, [])
            self.metrics.elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
            return TimetableResult(
                status=SolverStatus.FEASIBLE,
                message="No sessions to schedule.",
                sessions=[],
                feasibility=feasibility,
                verification=verification,
                metrics=self.metrics,
            )

        occupancy = comp.create_initial_occupancy()
        domain_store = DomainStore(comp.var_candidates)
        trail = UndoTrail()
        assignments = array("i", [-1] * num_vars)
        dead_end_cache: set[bytes] = set()
        deadline = start_time + self.problem.config.timeout_seconds

        # Pre-check immediate domain emptiness
        for vid in range(num_vars):
            if domain_store.is_empty(vid):
                self.metrics.elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
                return TimetableResult(
                    status=SolverStatus.INFEASIBLE,
                    message=f"Variable {comp.variables[vid].load_id} has an empty initial domain.",
                    sessions=[],
                    feasibility=feasibility,
                    verification=None,
                    metrics=self.metrics,
                )

        # Place fixed activities first deterministically
        trail.push_checkpoint()
        for vid, var in enumerate(comp.variables):
            if not var.is_fixed:
                continue
            placed_fixed = False
            for cid in domain_store.active_candidates(vid):
                cand = comp.candidates[cid]
                if self._can_place(var, cand, occupancy):
                    self._assign_variable(var, cand, assignments, domain_store, occupancy, trail)
                    if self._forward_check_and_pigeonhole(var, cand, assignments, domain_store, occupancy, trail):
                        placed_fixed = True
                        break
            if not placed_fixed:
                trail.pop_checkpoint()
                self.metrics.elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
                return TimetableResult(
                    status=SolverStatus.INFEASIBLE,
                    message=f"Fixed activity '{var.load_id}' conflicts with schedule constraints.",
                    sessions=[],
                    feasibility=feasibility,
                    verification=None,
                    metrics=self.metrics,
                )

        unassigned_mask = 0
        for vid in range(num_vars):
            if assignments[vid] == -1:
                unassigned_mask |= 1 << vid

        status_code = self._backtrack(
            unassigned_mask=unassigned_mask,
            assignments=assignments,
            domain_store=domain_store,
            occupancy=occupancy,
            trail=trail,
            dead_end_cache=dead_end_cache,
            deadline=deadline,
        )

        self.metrics.cache_entries = len(dead_end_cache)
        self.metrics.elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 2)

        if status_code == _SEARCH_SOLVED:
            sessions = self._materialize_sessions(assignments)
            verification = verify_schedule(self.problem, sessions)
            if not verification.is_feasible:
                return TimetableResult(
                    status=SolverStatus.INFEASIBLE,
                    message="Post-solve verification detected constraint violations.",
                    sessions=[],
                    feasibility=feasibility,
                    verification=verification,
                    metrics=self.metrics,
                )
            return TimetableResult(
                status=SolverStatus.FEASIBLE,
                message=f"Successfully generated timetable for {len(sessions)} sessions with all 20 hard constraints verified.",
                sessions=sessions,
                feasibility=feasibility,
                verification=verification,
                metrics=self.metrics,
            )

        if status_code == _SEARCH_TIMEOUT:
            return TimetableResult(
                status=SolverStatus.TIMEOUT,
                message=f"Solver timed out after {self.problem.config.timeout_seconds:.1f}s.",
                sessions=[],
                feasibility=feasibility,
                verification=None,
                metrics=self.metrics,
            )

        if status_code == _SEARCH_CANCELLED:
            return TimetableResult(
                status=SolverStatus.CANCELLED,
                message="Solver execution was cancelled.",
                sessions=[],
                feasibility=feasibility,
                verification=None,
                metrics=self.metrics,
            )

        return TimetableResult(
            status=SolverStatus.INFEASIBLE,
            message="Search exhausted all valid combinations; problem is mathematically infeasible.",
            sessions=[],
            feasibility=feasibility,
            verification=None,
            metrics=self.metrics,
        )

    def _backtrack(
        self,
        unassigned_mask: int,
        assignments: array,
        domain_store: DomainStore,
        occupancy: OccupancyState,
        trail: UndoTrail,
        dead_end_cache: set[bytes],
        deadline: float,
    ) -> int:
        if unassigned_mask == 0:
            return _SEARCH_SOLVED

        if self.cancel_event is not None and self.cancel_event.is_set():
            return _SEARCH_CANCELLED

        if (self.metrics.nodes_explored & 31) == 0 and time.perf_counter() >= deadline:
            return _SEARCH_TIMEOUT

        state_key = self._canonical_state_key(unassigned_mask, assignments, occupancy)
        if state_key in dead_end_cache:
            self.metrics.cache_hits += 1
            return _SEARCH_UNSAT

        self.metrics.nodes_explored += 1

        # 4. MRV with Duration descending & Degree descending tie-breaking
        var_id = self._select_mrv_variable(unassigned_mask, domain_store, occupancy)
        if var_id == -1:
            return _SEARCH_UNSAT

        var = self.compiled.variables[var_id]
        ranked_cands = self._order_lcv_candidates(var, unassigned_mask, domain_store, occupancy)
        if not ranked_cands:
            if len(dead_end_cache) < self.max_cache_size:
                dead_end_cache.add(state_key)
            return _SEARCH_UNSAT

        # 7. Symmetry Breaking: track failed (day, start_period, teacher_idx, room_idx) at this node
        failed_attempts: set[tuple[int, int, int, int]] = set()
        # Also track failed (slot, teacher_idx) when rooms in the same equivalence group have identical masks & active tags
        failed_slot_teacher_room_sig: set[tuple[int, int, int, int, tuple[str, ...]]] = set()
        next_unassigned_mask = unassigned_mask & ~(1 << var_id)
        proven_unsat = True

        for cand in ranked_cands:
            attempt_key = (cand.day, cand.start_period, cand.teacher_idx, cand.room_idx)
            if attempt_key in failed_attempts:
                continue

            room_sig = (
                cand.slot,
                cand.teacher_idx,
                occupancy.room_mask[cand.room_idx],
                self.compiled.room_blocked_mask[cand.room_idx],
                self._room_active_tag_sig[cand.room_idx],
            )
            if room_sig in failed_slot_teacher_room_sig:
                continue

            if not self._can_place(var, cand, occupancy):
                continue

            trail.push_checkpoint()
            self._assign_variable(var, cand, assignments, domain_store, occupancy, trail)

            if self._forward_check_and_pigeonhole(var, cand, assignments, domain_store, occupancy, trail):
                child_status = self._backtrack(
                    unassigned_mask=next_unassigned_mask,
                    assignments=assignments,
                    domain_store=domain_store,
                    occupancy=occupancy,
                    trail=trail,
                    dead_end_cache=dead_end_cache,
                    deadline=deadline,
                )
                if child_status == _SEARCH_SOLVED:
                    return _SEARCH_SOLVED
                if child_status in (_SEARCH_TIMEOUT, _SEARCH_CANCELLED):
                    trail.pop_checkpoint()
                    proven_unsat = False
                    return child_status

            trail.pop_checkpoint()
            self.metrics.backtracks += 1
            failed_attempts.add(attempt_key)
            failed_slot_teacher_room_sig.add(room_sig)

        # 8. Failure Caching: cache ONLY mathematically proven dead-ends
        if proven_unsat and len(dead_end_cache) < self.max_cache_size:
            dead_end_cache.add(state_key)
        return _SEARCH_UNSAT

    def _select_mrv_variable(
        self,
        unassigned_mask: int,
        domain_store: DomainStore,
        occupancy: OccupancyState,
    ) -> int:
        comp = self.compiled
        variables = comp.variables
        cands = comp.candidates
        dense_arrs = domain_store._dense
        sizes = domain_store._sizes
        var_cands_all = domain_store.var_candidates

        # Precompute bitmask of incomplete open 2-hour practical windows per class
        open_win_mask: list[int] = [0] * len(comp.classes)
        num_slots = comp.num_slots
        start_counts = occupancy.class_practical_start_count
        for c_idx in range(len(comp.classes)):
            num_b = len(comp.class_batches[c_idx])
            if num_b <= 1:
                continue
            base = c_idx * num_slots
            m = 0
            for s in range(num_slots):
                cnt = start_counts[base + s]
                if 0 < cnt < num_b:
                    m |= 1 << s
            open_win_mask[c_idx] = m

        best_vid = -1
        best_key = (10**9, 10**9, 0, 0, 10**9)
        mask = unassigned_mask
        while mask:
            lsb = mask & -mask
            vid = lsb.bit_length() - 1
            mask ^= lsb
            sz = sizes[vid]
            if sz == 0:
                return -1
            v = variables[vid]
            if sz == 1:
                tier = 0
            elif v.session_type == SessionType.PRACTICAL and open_win_mask[v.class_idx] != 0:
                owm = open_win_mask[v.class_idx]
                dense = dense_arrs[vid]
                vcands = var_cands_all[vid]
                can_join = False
                for i in range(sz):
                    if (owm & (1 << cands[vcands[dense[i]]].slot)) != 0:
                        can_join = True
                        break
                tier = 1 if can_join else 2
            else:
                tier = 2

            key = (tier, sz, -v.duration, -v.degree, vid)
            if key < best_key:
                best_key = key
                best_vid = vid
        return best_vid

    def _order_lcv_candidates(
        self,
        var: CSPVariable,
        unassigned_mask: int,
        domain_store: DomainStore,
        occupancy: OccupancyState,
    ) -> list[CandidatePlacement]:
        comp = self.compiled
        cands = comp.candidates
        active_ids = domain_store.active_candidates(var.var_id)
        num_days = comp.num_days
        periods_per_day = comp.periods_per_day
        class_idx = var.class_idx
        subject_idx = var.subject_idx
        cs_pair = class_idx * len(comp.subjects) + subject_idx
        day_mask_subj = occupancy.class_subject_day_mask[cs_pair]

        # Check if class still has unassigned 2-hour practicals when ordering a lecture,
        # or count free laboratory rooms per slot when opening a new practical window
        has_unassigned_practicals = False
        free_labs_cache: dict[int, int] = {}
        target_batch_parallel = min(len(comp.class_batches[class_idx]), 3) if comp.class_batches[class_idx] else 1
        if var.session_type == SessionType.LECTURE:
            m = unassigned_mask
            while m:
                lsb = m & -m
                uid = lsb.bit_length() - 1
                m ^= lsb
                uv = comp.variables[uid]
                if uv.class_idx == class_idx and uv.session_type == SessionType.PRACTICAL:
                    has_unassigned_practicals = True
                    break

        scored: list[tuple[tuple[int, int, int, int, int, int], CandidatePlacement]] = []
        room_mask_arr = occupancy.room_mask
        room_blk_arr = comp.room_blocked_mask
        lab_indices = self._lab_room_indices
        for cid in active_ids:
            cand = cands[cid]
            if not self._can_place(var, cand, occupancy):
                continue

            penalty = 0
            d = cand.day
            p = cand.start_period
            slot = cand.slot

            if var.session_type == SessionType.PRACTICAL:
                # Strongly prefer packing parallel batch practicals onto shared class lab windows
                c_slot = class_idx * comp.num_slots + slot
                existing_batches = occupancy.class_practical_start_count[c_slot]
                if existing_batches > 0:
                    penalty -= 1500 + 150 * existing_batches
                else:
                    free_labs = free_labs_cache.get(slot)
                    if free_labs is None:
                        sm = cand.slot_mask
                        cnt_labs = 0
                        for r_i in lab_indices:
                            if ((room_mask_arr[r_i] | room_blk_arr[r_i]) & sm) == 0:
                                cnt_labs += 1
                        free_labs = cnt_labs
                        free_labs_cache[slot] = cnt_labs
                    if free_labs < target_batch_parallel:
                        # Avoid opening a new practical window where too few labs remain to pack all batches
                        penalty += 900 * (target_batch_parallel - free_labs)
                    else:
                        penalty -= 25 * min(free_labs, 4)
                    # Prefer even-aligned 2-hour block starts (0, 2, 4, 6) to avoid stranding odd 1-hr gaps
                    if (p % 2) == 1:
                        penalty += 150
            else:
                # Lecture: avoid stranding an isolated 1-hour slot that breaks a 2-hour lab pair
                if has_unassigned_practicals:
                    pair_p = p + 1 if (p % 2 == 0) else p - 1
                    if 0 <= pair_p < periods_per_day:
                        pair_slot = d * periods_per_day + pair_p
                        pair_mask = 1 << pair_slot
                        pair_free = (
                            (occupancy.break_slot_mask & pair_mask) == 0
                            and (occupancy.class_blocked_mask[class_idx] & pair_mask) == 0
                            and (occupancy.class_lecture_mask[class_idx] & pair_mask) == 0
                            and (occupancy.class_batch_union_mask[class_idx] & pair_mask) == 0
                        )
                        if pair_free:
                            penalty += 220

            # Even subject spread across working days
            cs_day_count = occupancy.class_subject_daily_count[cs_pair * num_days + d]
            penalty += cs_day_count * 80
            if (day_mask_subj & (1 << d)) != 0:
                penalty += 60
            if d > 0 and (day_mask_subj & (1 << (d - 1))) != 0:
                penalty += 20
            if d + 1 < num_days and (day_mask_subj & (1 << (d + 1))) != 0:
                penalty += 20

            # Balance daily load across days for both class and teacher
            class_load = occupancy.class_daily_hours[class_idx * num_days + d]
            teacher_load = occupancy.teacher_daily_hours[cand.teacher_idx * num_days + d]
            penalty += class_load * 12 + teacher_load * 8

            key = (
                penalty,
                d,
                p,
                cand.room_idx,
                cand.teacher_idx,
                cand.cand_id,
            )
            scored.append((key, cand))

        scored.sort(key=lambda item: item[0])
        return [item[1] for item in scored]

    def _can_place(self, var: CSPVariable, cand: CandidatePlacement, occupancy: OccupancyState) -> bool:
        if var.session_type == SessionType.LECTURE:
            return occupancy.can_place_lecture(
                day=cand.day,
                slot=cand.slot,
                slot_mask=cand.slot_mask,
                teacher_idx=cand.teacher_idx,
                room_idx=cand.room_idx,
                class_idx=var.class_idx,
                subject_idx=var.subject_idx,
            )
        return occupancy.can_place_practical(
            day=cand.day,
            slot=cand.slot,
            slot_mask=cand.slot_mask,
            teacher_idx=cand.teacher_idx,
            room_idx=cand.room_idx,
            class_idx=var.class_idx,
            batch_idx=var.batch_idx,
            subject_idx=var.subject_idx,
        )

    def _assign_variable(
        self,
        var: CSPVariable,
        cand: CandidatePlacement,
        assignments: array,
        domain_store: DomainStore,
        occupancy: OccupancyState,
        trail: UndoTrail,
    ) -> None:
        trail.set_assign(assignments, var.var_id, cand.cand_id)
        if var.session_type == SessionType.LECTURE:
            occupancy.place_lecture(
                day=cand.day,
                slot=cand.slot,
                slot_mask=cand.slot_mask,
                teacher_idx=cand.teacher_idx,
                room_idx=cand.room_idx,
                class_idx=var.class_idx,
                subject_idx=var.subject_idx,
                trail=trail,
            )
        else:
            occupancy.place_practical(
                day=cand.day,
                slot=cand.slot,
                slot_mask=cand.slot_mask,
                teacher_idx=cand.teacher_idx,
                room_idx=cand.room_idx,
                class_idx=var.class_idx,
                batch_idx=var.batch_idx,
                subject_idx=var.subject_idx,
                trail=trail,
            )

    def _forward_check_and_pigeonhole(
        self,
        var: CSPVariable,
        cand: CandidatePlacement,
        assignments: array,
        domain_store: DomainStore,
        occupancy: OccupancyState,
        trail: UndoTrail,
    ) -> bool:
        comp = self.compiled
        cands = comp.candidates
        variables = comp.variables
        sym_group_id = var.symmetry_group_id
        sym_rank = var.symmetry_rank
        can_lec = occupancy.can_place_lecture
        can_prac = occupancy.can_place_practical
        dense_arrs = domain_store._dense
        sparse_arrs = domain_store._sparse
        sizes = domain_store._sizes
        var_cands_all = domain_store.var_candidates
        pruned_total = 0

        # 6A. Forward Checking over neighbor variables (zero-closure in-place sparse-set pruning)
        assigned_class = var.class_idx
        assigned_teacher = cand.teacher_idx
        assigned_room = cand.room_idx
        assigned_slot_mask = cand.slot_mask

        for nbr_id in comp.neighbors[var.var_id]:
            if assignments[nbr_id] != -1:
                continue
            sz = sizes[nbr_id]
            if sz == 0:
                return False

            nbr_var = variables[nbr_id]
            same_sym = nbr_var.symmetry_group_id == sym_group_id
            dense = dense_arrs[nbr_id]
            sparse = sparse_arrs[nbr_id]
            vcands = var_cands_all[nbr_id]
            old_sz = sz
            i = 0
            recorded = False

            # Fast room-only path: if class and teacher don't overlap, ONLY candidates at
            # (assigned_room, overlapping slot_mask) can possibly become invalid.
            if (
                not same_sym
                and nbr_var.class_idx != assigned_class
                and assigned_teacher not in nbr_var.candidate_teacher_indices
            ):
                while i < sz:
                    local_idx = dense[i]
                    c = cands[vcands[local_idx]]
                    if c.room_idx == assigned_room and (c.slot_mask & assigned_slot_mask) != 0:
                        if not recorded:
                            trail.record_domain_size(sizes, nbr_id, old_sz)
                            recorded = True
                        sz -= 1
                        if i != sz:
                            last_val = dense[sz]
                            dense[i] = last_val
                            dense[sz] = local_idx
                            sparse[last_val] = i
                            sparse[local_idx] = sz
                    else:
                        i += 1
                if recorded:
                    sizes[nbr_id] = sz
                    pruned_total += old_sz - sz
                    if sz == 0:
                        self.metrics.forward_prunings += pruned_total
                        return False
                continue

            min_slot = cand.slot + (nbr_var.symmetry_rank - sym_rank) if (same_sym and nbr_var.symmetry_rank > sym_rank) else -1
            max_slot = cand.slot + (nbr_var.symmetry_rank - sym_rank) if (same_sym and nbr_var.symmetry_rank < sym_rank) else 10**9
            n_class = nbr_var.class_idx
            n_subj = nbr_var.subject_idx
            n_batch = nbr_var.batch_idx
            is_lec = nbr_var.session_type == SessionType.LECTURE

            while i < sz:
                local_idx = dense[i]
                c = cands[vcands[local_idx]]
                keep = True
                if same_sym:
                    if c.slot < min_slot or c.slot > max_slot:
                        keep = False
                if keep:
                    if is_lec:
                        keep = can_lec(c.day, c.slot, c.slot_mask, c.teacher_idx, c.room_idx, n_class, n_subj)
                    else:
                        keep = can_prac(c.day, c.slot, c.slot_mask, c.teacher_idx, c.room_idx, n_class, n_batch, n_subj)
                if keep:
                    i += 1
                else:
                    if not recorded:
                        trail.record_domain_size(sizes, nbr_id, old_sz)
                        recorded = True
                    sz -= 1
                    if i != sz:
                        last_val = dense[sz]
                        dense[i] = last_val
                        dense[sz] = local_idx
                        sparse[last_val] = i
                        sparse[local_idx] = sz

            if recorded:
                sizes[nbr_id] = sz
                pruned_total += old_sz - sz
                if sz == 0:
                    self.metrics.forward_prunings += pruned_total
                    return False

        self.metrics.forward_prunings += pruned_total

        # 6B. Pigeonhole Lookahead on affected class, batches, subjects, and teacher
        if not self._pigeonhole_check(var.class_idx, cand.teacher_idx, assignments, domain_store, occupancy):
            self.metrics.pigeonhole_prunings += 1
            return False
        return True

    def _pigeonhole_check(
        self,
        class_idx: int,
        teacher_idx: int,
        assignments: array,
        domain_store: DomainStore,
        occupancy: OccupancyState,
    ) -> bool:
        comp = self.compiled
        num_days = comp.num_days
        periods_per_day = comp.periods_per_day
        cands = comp.candidates
        variables = comp.variables
        dense_arrs = domain_store._dense
        sizes = domain_store._sizes
        var_cands_all = domain_store.var_candidates

        # 1) Class-level available slots vs remaining required hours
        rem_lectures = 0
        rem_lec_by_subj: dict[int, list[int]] = {}
        rem_prac_by_batch: dict[int, list[int]] = {}
        rem_prac_by_sole_teacher: dict[int, int] = {}

        for vid in self._class_var_ids[class_idx]:
            if assignments[vid] != -1:
                continue
            v = variables[vid]
            if v.session_type == SessionType.LECTURE:
                rem_lectures += 1
                rem_lec_by_subj.setdefault(v.subject_idx, []).append(vid)
            else:
                rem_prac_by_batch.setdefault(v.batch_idx, []).append(vid)
                if len(v.candidate_teacher_indices) == 1:
                    t_i = v.candidate_teacher_indices[0]
                    rem_prac_by_sole_teacher[t_i] = rem_prac_by_sole_teacher.get(t_i, 0) + 1

        class_blocked = occupancy.class_blocked_mask[class_idx] | occupancy.break_slot_mask
        class_used = occupancy.class_lecture_mask[class_idx] | occupancy.class_batch_union_mask[class_idx]
        class_unavailable = class_blocked | class_used
        class_avail_slots = 0
        max_disjoint_2h_windows = 0
        day_has_class_cap = [False] * num_days
        for d in range(num_days):
            used_hours = occupancy.class_daily_hours[class_idx * num_days + d]
            cap_rem = comp.class_max_daily[class_idx] - used_hours
            if cap_rem <= 0:
                continue
            day_free = 0
            day_2h_pairs = 0
            base = d * periods_per_day
            p = 0
            while p < periods_per_day:
                is_free = (class_unavailable & (1 << (base + p))) == 0
                if is_free:
                    day_free += 1
                p += 1
            if cap_rem >= 2:
                p = 0
                while p + 1 < periods_per_day:
                    pair_mask = (1 << (base + p)) | (1 << (base + p + 1))
                    if (class_unavailable & pair_mask) == 0:
                        day_2h_pairs += 1
                        p += 2
                    else:
                        p += 1
                max_disjoint_2h_windows += min(day_2h_pairs, cap_rem // 2)
            usable = day_free if day_free < cap_rem else cap_rem
            if usable > 0:
                day_has_class_cap[d] = True
                class_avail_slots += usable

        min_extra_prac_windows = 0
        started_windows = [
            s
            for s in range(comp.num_slots)
            if occupancy.class_practical_start_count[class_idx * comp.num_slots + s] > 0
        ]
        for b_idx, vids in rem_prac_by_batch.items():
            distinct_slots: set[int] = set()
            for vid in vids:
                sz = sizes[vid]
                dense = dense_arrs[vid]
                vcands = var_cands_all[vid]
                for i in range(sz):
                    distinct_slots.add(cands[vcands[dense[i]]].slot)
            if len(distinct_slots) < len(vids):
                return False

            joinable = 0
            b_mask = occupancy.batch_mask[b_idx]
            for s in started_windows:
                s_mask = (1 << s) | (1 << (s + 1))
                if (b_mask & s_mask) == 0:
                    joinable += 1
            extra_for_b = len(vids) - joinable
            if extra_for_b > min_extra_prac_windows:
                min_extra_prac_windows = extra_for_b

        # Sole-teacher practical lower bound: a teacher with k practicals in this class
        # cannot teach two in the same window, and can only join open windows where free.
        for t_i, t_cnt in rem_prac_by_sole_teacher.items():
            if t_cnt <= min_extra_prac_windows:
                continue
            t_mask = occupancy.teacher_mask[t_i]
            t_joinable = 0
            for s in started_windows:
                s_mask = (1 << s) | (1 << (s + 1))
                if (t_mask & s_mask) == 0:
                    t_joinable += 1
            extra_for_t = t_cnt - t_joinable
            if extra_for_t > min_extra_prac_windows:
                min_extra_prac_windows = extra_for_t

        if min_extra_prac_windows > max_disjoint_2h_windows:
            return False

        if rem_lectures + 2 * min_extra_prac_windows > class_avail_slots:
            return False

        # 2) Daily subject-cap pigeonhole bound for class lectures
        num_subjects = len(comp.subjects)
        for subj_idx, vids in rem_lec_by_subj.items():
            max_daily = comp.subject_max_daily_lectures[subj_idx]
            active_days_mask = 0
            for vid in vids:
                sz = sizes[vid]
                dense = dense_arrs[vid]
                vcands = var_cands_all[vid]
                for i in range(sz):
                    active_days_mask |= 1 << cands[vcands[dense[i]]].day
            cap_avail = 0
            cs_base = (class_idx * num_subjects + subj_idx) * num_days
            for d in range(num_days):
                if not day_has_class_cap[d] or (active_days_mask & (1 << d)) == 0:
                    continue
                rem_day = max_daily - occupancy.class_subject_daily_count[cs_base + d]
                if rem_day > 0:
                    cap_avail += rem_day
            if cap_avail < len(vids):
                return False
            needed_days = math.ceil(len(vids) / max_daily)
            if active_days_mask.bit_count() < needed_days:
                return False

        # 3) Teacher remaining weekly & daily capacity check (for sole-teacher variables)
        req_teacher_hours = 0
        for vid in self._sole_teacher_var_ids[teacher_idx]:
            if assignments[vid] == -1:
                req_teacher_hours += variables[vid].duration
        if req_teacher_hours > 0:
            if occupancy.teacher_weekly_hours[teacher_idx] + req_teacher_hours > comp.teacher_max_weekly[teacher_idx]:
                return False
            t_unavailable = occupancy.teacher_blocked_mask[teacher_idx] | occupancy.break_slot_mask | occupancy.teacher_mask[teacher_idx]
            t_avail = 0
            for d in range(num_days):
                rem_d = comp.teacher_max_daily[teacher_idx] - occupancy.teacher_daily_hours[teacher_idx * num_days + d]
                if rem_d <= 0:
                    continue
                free_d = 0
                base = d * periods_per_day
                for p in range(periods_per_day):
                    if (t_unavailable & (1 << (base + p))) == 0:
                        free_d += 1
                t_avail += free_d if free_d < rem_d else rem_d
            if t_avail < req_teacher_hours:
                return False

        return True

    def _canonical_state_key(
        self,
        unassigned_mask: int,
        assignments: array,
        occupancy: OccupancyState,
    ) -> bytes:
        """Build an exact canonical state key projected onto unassigned variables and resource occupancy."""
        comp = self.compiled
        cands = comp.candidates
        # Include symmetry group lower/upper slot bounds for partially assigned symmetry groups
        sym_bounds: list[int] = []
        for group in comp.symmetry_groups:
            if len(group) <= 1:
                continue
            has_unassigned = False
            min_assigned_slot = -1
            for vid in group:
                cid = assignments[vid]
                if cid == -1:
                    has_unassigned = True
                else:
                    s = cands[cid].slot
                    if s > min_assigned_slot:
                        min_assigned_slot = s
            if has_unassigned and min_assigned_slot != -1:
                sym_bounds.append(min_assigned_slot)
            else:
                sym_bounds.append(-1)

        parts = [
            unassigned_mask.to_bytes((len(comp.variables) + 7) // 8 + 1, "little"),
            b"|",
            bytes(occupancy.teacher_slot),
            bytes(occupancy.room_slot),
            bytes(occupancy.class_lecture_slot),
            bytes(occupancy.batch_slot),
            occupancy.teacher_daily_hours.tobytes(),
            occupancy.teacher_weekly_hours.tobytes(),
            occupancy.class_daily_hours.tobytes(),
            occupancy.class_subject_daily_count.tobytes(),
            occupancy.batch_subject_daily_count.tobytes(),
            occupancy.batch_daily_practicals.tobytes(),
            occupancy.class_practical_start_count.tobytes(),
            array("i", sym_bounds).tobytes(),
        ]
        return b"".join(parts)

    def _materialize_sessions(self, assignments: array) -> list[ScheduledSession]:
        comp = self.compiled
        cfg = self.problem.config
        sessions: list[ScheduledSession] = []

        for vid, var in enumerate(comp.variables):
            cid = assignments[vid]
            cand = comp.candidates[cid]
            teacher = comp.teachers[cand.teacher_idx]
            room = comp.rooms[cand.room_idx]
            cls_obj = comp.classes[var.class_idx]
            subj = comp.subjects[var.subject_idx]
            batch_id = comp.batches[var.batch_idx].id if var.batch_idx >= 0 else None

            sessions.append(
                ScheduledSession(
                    variable_id=vid,
                    load_id=var.load_id,
                    class_id=cls_obj.id,
                    subject_code=subj.code,
                    subject_name=subj.name,
                    session_type=var.session_type,
                    day=cand.day,
                    day_name=cfg.days[cand.day],
                    start_period=cand.start_period,
                    duration=cand.duration,
                    teacher_id=teacher.id,
                    teacher_name=teacher.name,
                    room_id=room.id,
                    room_name=room.name,
                    batch_id=batch_id,
                    is_fixed=var.is_fixed,
                )
            )

        sessions.sort(key=lambda s: (s.class_id, s.day, s.start_period, s.batch_id or ""))
        return sessions


def solve_timetable(
    problem: TimetableProblem,
    cancel_event: Optional[threading.Event] = None,
) -> TimetableResult:
    """Convenience entry point to solve a TimetableProblem deterministically."""
    return TimetableSolver(problem=problem, cancel_event=cancel_event).solve()
