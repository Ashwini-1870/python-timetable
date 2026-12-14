"""Flat typed-array & bitmask resource occupancy tracker for O(1) conflict checks."""

from __future__ import annotations

from array import array
from typing import Optional

from src.engine.undo_trail import UndoTrail

try:
    import numpy as np  # type: ignore

    NUMPY_AVAILABLE = True
except ImportError:  # pragma: no cover - pure Python bytearray/array('i') fallback
    np = None
    NUMPY_AVAILABLE = False


class OccupancyState:
    """Flat typed-array & bitmask state for teachers, rooms, classes, batches, and subjects."""

    __slots__ = (
        "num_days",
        "periods_per_day",
        "num_slots",
        "num_teachers",
        "num_rooms",
        "num_classes",
        "num_batches",
        "num_subjects",
        "max_daily_practicals_per_batch",
        "teacher_slot",
        "room_slot",
        "class_lecture_slot",
        "batch_slot",
        "teacher_mask",
        "room_mask",
        "class_lecture_mask",
        "class_batch_union_mask",
        "batch_mask",
        "teacher_daily_hours",
        "teacher_weekly_hours",
        "class_daily_hours",
        "class_batch_slot_count",
        "class_practical_start_count",
        "class_subject_daily_count",
        "class_subject_day_mask",
        "batch_subject_daily_count",
        "batch_daily_practicals",
        "teacher_max_daily",
        "teacher_max_weekly",
        "class_max_daily",
        "subject_max_daily_lectures",
        "teacher_blocked_mask",
        "room_blocked_mask",
        "class_blocked_mask",
        "break_slot_mask",
    )

    def __init__(
        self,
        num_days: int,
        periods_per_day: int,
        teacher_max_daily: array,
        teacher_max_weekly: array,
        class_max_daily: array,
        subject_max_daily_lectures: array,
        teacher_blocked_mask: list[int],
        room_blocked_mask: list[int],
        class_blocked_mask: list[int],
        break_slot_mask: int,
        num_batches: int,
        max_daily_practicals_per_batch: int = 2,
    ) -> None:
        self.num_days = num_days
        self.periods_per_day = periods_per_day
        self.num_slots = num_days * periods_per_day
        self.num_teachers = len(teacher_max_daily)
        self.num_rooms = len(room_blocked_mask)
        self.num_classes = len(class_max_daily)
        self.num_batches = num_batches
        self.num_subjects = len(subject_max_daily_lectures)
        self.max_daily_practicals_per_batch = max_daily_practicals_per_batch

        # Flat uint8 bytearrays for zero-copy cell access
        self.teacher_slot = bytearray(self.num_teachers * self.num_slots)
        self.room_slot = bytearray(self.num_rooms * self.num_slots)
        self.class_lecture_slot = bytearray(self.num_classes * self.num_slots)
        self.batch_slot = bytearray(self.num_batches * self.num_slots)

        # Integer bitmasks per resource for O(1) multi-period collision tests
        self.teacher_mask: list[int] = [0] * self.num_teachers
        self.room_mask: list[int] = [0] * self.num_rooms
        self.class_lecture_mask: list[int] = [0] * self.num_classes
        self.class_batch_union_mask: list[int] = [0] * self.num_classes
        self.batch_mask: list[int] = [0] * self.num_batches

        # Typed int32 arrays for workloads & synchronization counters
        self.teacher_daily_hours = array("i", [0] * (self.num_teachers * self.num_days))
        self.teacher_weekly_hours = array("i", [0] * self.num_teachers)
        self.class_daily_hours = array("i", [0] * (self.num_classes * self.num_days))
        self.class_batch_slot_count = array("i", [0] * (self.num_classes * self.num_slots))
        self.class_practical_start_count = array("i", [0] * (self.num_classes * self.num_slots))
        self.class_subject_daily_count = array(
            "i", [0] * (self.num_classes * self.num_subjects * self.num_days)
        )
        self.class_subject_day_mask: list[int] = [0] * (self.num_classes * self.num_subjects)
        self.batch_subject_daily_count = array(
            "i", [0] * (self.num_batches * self.num_subjects * self.num_days)
        )
        self.batch_daily_practicals = array("i", [0] * (self.num_batches * self.num_days))

        self.teacher_max_daily = teacher_max_daily
        self.teacher_max_weekly = teacher_max_weekly
        self.class_max_daily = class_max_daily
        self.subject_max_daily_lectures = subject_max_daily_lectures
        self.teacher_blocked_mask = teacher_blocked_mask
        self.room_blocked_mask = room_blocked_mask
        self.class_blocked_mask = class_blocked_mask
        self.break_slot_mask = break_slot_mask

    def as_numpy_views(self) -> Optional[dict[str, object]]:
        """Optional zero-copy NumPy uint8/int32 views when NumPy is available."""
        if not NUMPY_AVAILABLE:
            return None
        return {
            "teacher_slot": np.frombuffer(self.teacher_slot, dtype=np.uint8).reshape(
                self.num_teachers, self.num_slots
            ),
            "room_slot": np.frombuffer(self.room_slot, dtype=np.uint8).reshape(
                self.num_rooms, self.num_slots
            ),
            "teacher_weekly_hours": np.frombuffer(self.teacher_weekly_hours, dtype=np.int32),
            "class_daily_hours": np.frombuffer(self.class_daily_hours, dtype=np.int32).reshape(
                self.num_classes, self.num_days
            ),
        }

    def can_place_lecture(
        self,
        day: int,
        slot: int,
        slot_mask: int,
        teacher_idx: int,
        room_idx: int,
        class_idx: int,
        subject_idx: int,
    ) -> bool:
        if (self.teacher_mask[teacher_idx] & slot_mask) != 0:
            return False
        if (self.room_mask[room_idx] & slot_mask) != 0:
            return False
        if (self.class_lecture_mask[class_idx] & slot_mask) != 0:
            return False
        if (self.class_batch_union_mask[class_idx] & slot_mask) != 0:
            return False

        if self.teacher_daily_hours[teacher_idx * self.num_days + day] + 1 > self.teacher_max_daily[teacher_idx]:
            return False
        if self.teacher_weekly_hours[teacher_idx] + 1 > self.teacher_max_weekly[teacher_idx]:
            return False
        if self.class_daily_hours[class_idx * self.num_days + day] + 1 > self.class_max_daily[class_idx]:
            return False

        cs_idx = (class_idx * self.num_subjects + subject_idx) * self.num_days + day
        if self.class_subject_daily_count[cs_idx] + 1 > self.subject_max_daily_lectures[subject_idx]:
            return False
        return True

    def can_place_practical(
        self,
        day: int,
        slot: int,
        slot_mask: int,
        teacher_idx: int,
        room_idx: int,
        class_idx: int,
        batch_idx: int,
        subject_idx: int,
    ) -> bool:
        if (self.teacher_mask[teacher_idx] & slot_mask) != 0:
            return False
        if (self.room_mask[room_idx] & slot_mask) != 0:
            return False
        if (self.class_lecture_mask[class_idx] & slot_mask) != 0:
            return False
        if (self.batch_mask[batch_idx] & slot_mask) != 0:
            return False

        # HC14: Parallel batch practical synchronization (no staggered 1-hour overlaps)
        c_slot = class_idx * self.num_slots + slot
        is_existing_window = self.class_practical_start_count[c_slot] > 0
        if not is_existing_window:
            if self.class_batch_slot_count[c_slot] != 0 or self.class_batch_slot_count[c_slot + 1] != 0:
                return False
            if self.class_daily_hours[class_idx * self.num_days + day] + 2 > self.class_max_daily[class_idx]:
                return False

        if self.teacher_daily_hours[teacher_idx * self.num_days + day] + 2 > self.teacher_max_daily[teacher_idx]:
            return False
        if self.teacher_weekly_hours[teacher_idx] + 2 > self.teacher_max_weekly[teacher_idx]:
            return False

        bs_idx = (batch_idx * self.num_subjects + subject_idx) * self.num_days + day
        if self.batch_subject_daily_count[bs_idx] >= 1:
            return False

        b_day = batch_idx * self.num_days + day
        if self.batch_daily_practicals[b_day] + 1 > self.max_daily_practicals_per_batch:
            return False
        return True

    def place_lecture(
        self,
        day: int,
        slot: int,
        slot_mask: int,
        teacher_idx: int,
        room_idx: int,
        class_idx: int,
        subject_idx: int,
        trail: UndoTrail,
    ) -> None:
        trail.set_byte(self.teacher_slot, teacher_idx * self.num_slots + slot, 1)
        trail.set_byte(self.room_slot, room_idx * self.num_slots + slot, 1)
        trail.set_byte(self.class_lecture_slot, class_idx * self.num_slots + slot, 1)

        trail.set_mask(self.teacher_mask, teacher_idx, self.teacher_mask[teacher_idx] | slot_mask)
        trail.set_mask(self.room_mask, room_idx, self.room_mask[room_idx] | slot_mask)
        trail.set_mask(self.class_lecture_mask, class_idx, self.class_lecture_mask[class_idx] | slot_mask)

        trail.add_int(self.teacher_daily_hours, teacher_idx * self.num_days + day, 1)
        trail.add_int(self.teacher_weekly_hours, teacher_idx, 1)
        trail.add_int(self.class_daily_hours, class_idx * self.num_days + day, 1)

        cs_pair = class_idx * self.num_subjects + subject_idx
        trail.add_int(self.class_subject_daily_count, cs_pair * self.num_days + day, 1)
        trail.set_mask(self.class_subject_day_mask, cs_pair, self.class_subject_day_mask[cs_pair] | (1 << day))

    def place_practical(
        self,
        day: int,
        slot: int,
        slot_mask: int,
        teacher_idx: int,
        room_idx: int,
        class_idx: int,
        batch_idx: int,
        subject_idx: int,
        trail: UndoTrail,
    ) -> None:
        trail.set_byte(self.teacher_slot, teacher_idx * self.num_slots + slot, 1)
        trail.set_byte(self.teacher_slot, teacher_idx * self.num_slots + slot + 1, 1)
        trail.set_byte(self.room_slot, room_idx * self.num_slots + slot, 1)
        trail.set_byte(self.room_slot, room_idx * self.num_slots + slot + 1, 1)
        trail.set_byte(self.batch_slot, batch_idx * self.num_slots + slot, 1)
        trail.set_byte(self.batch_slot, batch_idx * self.num_slots + slot + 1, 1)

        trail.set_mask(self.teacher_mask, teacher_idx, self.teacher_mask[teacher_idx] | slot_mask)
        trail.set_mask(self.room_mask, room_idx, self.room_mask[room_idx] | slot_mask)
        trail.set_mask(self.batch_mask, batch_idx, self.batch_mask[batch_idx] | slot_mask)

        c_slot = class_idx * self.num_slots + slot
        was_new_window = self.class_practical_start_count[c_slot] == 0
        trail.add_int(self.class_practical_start_count, c_slot, 1)
        trail.add_int(self.class_batch_slot_count, c_slot, 1)
        trail.add_int(self.class_batch_slot_count, c_slot + 1, 1)
        if was_new_window:
            trail.set_mask(
                self.class_batch_union_mask,
                class_idx,
                self.class_batch_union_mask[class_idx] | slot_mask,
            )
            trail.add_int(self.class_daily_hours, class_idx * self.num_days + day, 2)

        trail.add_int(self.teacher_daily_hours, teacher_idx * self.num_days + day, 2)
        trail.add_int(self.teacher_weekly_hours, teacher_idx, 2)

        bs_idx = (batch_idx * self.num_subjects + subject_idx) * self.num_days + day
        trail.add_int(self.batch_subject_daily_count, bs_idx, 1)
        trail.add_int(self.batch_daily_practicals, batch_idx * self.num_days + day, 1)
        cs_pair = class_idx * self.num_subjects + subject_idx
        trail.set_mask(self.class_subject_day_mask, cs_pair, self.class_subject_day_mask[cs_pair] | (1 << day))
