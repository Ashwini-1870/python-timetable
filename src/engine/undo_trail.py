"""Explicit reversible UndoTrail stack for zero-copy backtracking."""

from __future__ import annotations

from array import array
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.engine.domain_store import DomainStore

OP_DOMAIN_SIZE = 1
OP_BYTE = 2
OP_INT = 3
OP_MASK = 4
OP_ASSIGN = 5


class UndoTrail:
    """Tracks incremental state mutations and reverts them in O(1) per entry without deepcopy."""

    __slots__ = (
        "_ops",
        "_targets",
        "_indices",
        "_prev_values",
        "_checkpoints",
    )

    def __init__(self) -> None:
        self._ops: list[int] = []
        self._targets: list[object] = []
        self._indices: list[int] = []
        self._prev_values: list[int] = []
        self._checkpoints: list[int] = []

    def push_checkpoint(self) -> int:
        mark = len(self._ops)
        self._checkpoints.append(mark)
        return mark

    def record_domain_size(self, sizes: array, var_id: int, prev_size: int) -> None:
        self._ops.append(OP_DOMAIN_SIZE)
        self._targets.append(sizes)
        self._indices.append(var_id)
        self._prev_values.append(prev_size)

    def set_byte(self, buf: bytearray, idx: int, new_val: int) -> None:
        prev = buf[idx]
        if prev != new_val:
            self._ops.append(OP_BYTE)
            self._targets.append(buf)
            self._indices.append(idx)
            self._prev_values.append(prev)
            buf[idx] = new_val

    def set_int(self, buf: array, idx: int, new_val: int) -> None:
        prev = buf[idx]
        if prev != new_val:
            self._ops.append(OP_INT)
            self._targets.append(buf)
            self._indices.append(idx)
            self._prev_values.append(prev)
            buf[idx] = new_val

    def add_int(self, buf: array, idx: int, delta: int) -> None:
        if delta != 0:
            prev = buf[idx]
            self._ops.append(OP_INT)
            self._targets.append(buf)
            self._indices.append(idx)
            self._prev_values.append(prev)
            buf[idx] = prev + delta

    def set_mask(self, masks: list[int], idx: int, new_mask: int) -> None:
        prev = masks[idx]
        if prev != new_mask:
            self._ops.append(OP_MASK)
            self._targets.append(masks)
            self._indices.append(idx)
            self._prev_values.append(prev)
            masks[idx] = new_mask

    def set_assign(self, assignments: array, var_id: int, new_cand: int) -> None:
        prev = assignments[var_id]
        if prev != new_cand:
            self._ops.append(OP_ASSIGN)
            self._targets.append(assignments)
            self._indices.append(var_id)
            self._prev_values.append(prev)
            assignments[var_id] = new_cand

    def pop_checkpoint(self) -> None:
        mark = self._checkpoints.pop()
        ops = self._ops
        targets = self._targets
        indices = self._indices
        prevs = self._prev_values
        while len(ops) > mark:
            op = ops.pop()
            target = targets.pop()
            idx = indices.pop()
            prev = prevs.pop()
            if op == OP_DOMAIN_SIZE or op == OP_INT or op == OP_ASSIGN:
                target[idx] = prev  # type: ignore[index]
            elif op == OP_BYTE:
                target[idx] = prev  # type: ignore[index]
            elif op == OP_MASK:
                target[idx] = prev  # type: ignore[index]

    def clear(self) -> None:
        self._ops.clear()
        self._targets.clear()
        self._indices.clear()
        self._prev_values.clear()
        self._checkpoints.clear()

    @property
    def depth(self) -> int:
        return len(self._checkpoints)
