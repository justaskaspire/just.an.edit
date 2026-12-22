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

    groups = [list(group) for group in frame_groups if group]
    allocations = [0] * len(groups)
    allocated = 0
    while allocated < max_frames:
        added_this_round = False
        for index, group in enumerate(groups):
            if allocations[index] < len(group) and allocated < max_frames:
                allocations[index] += 1
                allocated += 1
                added_this_round = True
        if not added_this_round:
            break

    selected_by_group: list[list[T]] = []
    for group, count in zip(groups, allocations):
        if count == 0:
            continue
        if count == 1:
            # A single slot should represent the asset, not automatically its opening.
            indexes = [round((len(group) - 1) / 2)]
        else:
            indexes = [
                round(index * (len(group) - 1) / (count - 1))
                for index in range(count)
            ]
        selected_by_group.append([group[index] for index in indexes])

    # Interleave the temporally spread selections so assets remain balanced.
    selected: list[T] = []
    for position in range(max((len(group) for group in selected_by_group), default=0)):
        for group in selected_by_group:
            if position < len(group) and len(selected) < max_frames:
                selected.append(group[position])
    return selected
