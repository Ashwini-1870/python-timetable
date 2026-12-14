"""Sparse-Set DomainStore for O(1) candidate pruning and restoration."""

from __future__ import annotations

from array import array
from typing import Iterable

from src.engine.undo_trail import UndoTrail


class DomainStore:
    """Per-variable sparse-set domain backed by flat integer arrays.

    Each variable `v` has local candidate indices `0 .. D_v - 1` which map
    to global candidate IDs via `var_candidates[v][local_idx]`.
    Active local indices occupy `dense[v][0 : sizes[v]]`.
    """

    __slots__ = (
        "num_vars",
        "var_candidates",
        "_dense",
        "_sparse",
        "_sizes",
    )

    def __init__(self, var_candidates: list[tuple[int, ...]]) -> None:
        self.num_vars = len(var_candidates)
        self.var_candidates = var_candidates
        self._dense: list[array] = []
        self._sparse: list[array] = []
        self._sizes = array("i", [0] * self.num_vars)

        for v, cands in enumerate(var_candidates):
            n = len(cands)
            self._dense.append(array("i", range(n)))
            self._sparse.append(array("i", range(n)))
            self._sizes[v] = n

    def size(self, var_id: int) -> int:
        return self._sizes[var_id]

    def is_empty(self, var_id: int) -> bool:
        return self._sizes[var_id] == 0

    def active_candidates(self, var_id: int) -> list[int]:
        sz = self._sizes[var_id]
        dense = self._dense[var_id]
        cands = self.var_candidates[var_id]
        return [cands[dense[i]] for i in range(sz)]

    def active_local_indices(self, var_id: int) -> list[int]:
        sz = self._sizes[var_id]
        dense = self._dense[var_id]
        return [dense[i] for i in range(sz)]

    def first_candidate(self, var_id: int) -> int:
        return self.var_candidates[var_id][self._dense[var_id][0]]

    def remove_local_at_pos(self, var_id: int, pos: int, trail: UndoTrail) -> int:
        """Remove element currently at `pos` in dense[var_id]. Returns new domain size."""
        sz = self._sizes[var_id]
        if pos >= sz:
            return sz
        trail.record_domain_size(self._sizes, var_id, sz)
        last_pos = sz - 1
        dense = self._dense[var_id]
        if pos != last_pos:
            sparse = self._sparse[var_id]
            val = dense[pos]
            last_val = dense[last_pos]
            dense[pos] = last_val
            dense[last_pos] = val
            sparse[last_val] = pos
            sparse[val] = last_pos
        new_sz = last_pos
        self._sizes[var_id] = new_sz
        return new_sz

    def remove_local_value(self, var_id: int, local_idx: int, trail: UndoTrail) -> int:
        """O(1) removal by local candidate index."""
        pos = self._sparse[var_id][local_idx]
        sz = self._sizes[var_id]
        if pos >= sz:
            return sz
        return self.remove_local_at_pos(var_id, pos, trail)

    def restrict_to_local_index(self, var_id: int, local_idx: int, trail: UndoTrail) -> bool:
        """Collapse variable's domain to the single `local_idx`. Returns False if not active."""
        pos = self._sparse[var_id][local_idx]
        sz = self._sizes[var_id]
        if pos >= sz:
            return False
        if sz == 1:
            return True
        trail.record_domain_size(self._sizes, var_id, sz)
        dense = self._dense[var_id]
        if pos != 0:
            sparse = self._sparse[var_id]
            first_val = dense[0]
            dense[0] = local_idx
            dense[pos] = first_val
            sparse[local_idx] = 0
            sparse[first_val] = pos
        self._sizes[var_id] = 1
        return True

    def prune_incompatible(
        self,
        var_id: int,
        predicate_keep: object,
        trail: UndoTrail,
    ) -> int:
        """Iterate active local indices in-place and remove any failing `predicate_keep(cand_id)`.

        Returns the resulting domain size.
        """
        sz = self._sizes[var_id]
        dense = self._dense[var_id]
        sparse = self._sparse[var_id]
        cands = self.var_candidates[var_id]
        i = 0
        recorded = False
        while i < sz:
            local_idx = dense[i]
            cand_id = cands[local_idx]
            if predicate_keep(cand_id):  # type: ignore[operator]
                i += 1
            else:
                if not recorded:
                    trail.record_domain_size(self._sizes, var_id, sz)
                    recorded = True
                sz -= 1
                if i != sz:
                    last_val = dense[sz]
                    dense[i] = last_val
                    dense[sz] = local_idx
                    sparse[last_val] = i
                    sparse[local_idx] = sz
        self._sizes[var_id] = sz
        return sz

    def iter_sizes(self) -> Iterable[int]:
        return self._sizes
