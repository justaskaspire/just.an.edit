"""Fairly allocate a bounded visual-analysis frame budget across source assets."""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import TypeVar

T = TypeVar("T")

MAX_VISUAL_ANALYSIS_FRAMES = 6


def select_balanced_keyframes(
    frame_groups: Iterable[Sequence[T]],
    *,
    max_frames: int = MAX_VISUAL_ANALYSIS_FRAMES,
) -> list[T]:
    """Select frames round-robin so early assets cannot consume the whole budget.

    Frame order within each asset is preserved. The input groups are not mutated.
    The hard ceiling matches the current vision adapter's six-frame request bound.
    """
    if isinstance(max_frames, bool) or not isinstance(max_frames, int):
        raise ValueError("max_frames must be an integer")
    if not 1 <= max_frames <= MAX_VISUAL_ANALYSIS_FRAMES:
        raise ValueError(
            f"max_frames must be between 1 and {MAX_VISUAL_ANALYSIS_FRAMES}"
        )

    pending = [list(group) for group in frame_groups if group]
    selected: list[T] = []
    while len(selected) < max_frames:
        added_this_round = False
        for group in pending:
            if group and len(selected) < max_frames:
                selected.append(group.pop(0))
                added_this_round = True
        if not added_this_round:
            break
    return selected
