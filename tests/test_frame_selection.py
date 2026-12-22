"""Tests for fair allocation of the bounded visual-analysis frame budget."""
import pytest

from ai.frame_selection import select_balanced_keyframes


def test_select_balanced_keyframes_round_robins_and_spans_each_asset():
    first = ["a1", "a2", "a3", "a4", "a5", "a6"]
    second = ["b1", "b2", "b3", "b4", "b5", "b6"]

    selected = select_balanced_keyframes([first, second])

    assert selected == ["a1", "b1", "a3", "b3", "a6", "b6"]
    assert first == ["a1", "a2", "a3", "a4", "a5", "a6"]
    assert second == ["b1", "b2", "b3", "b4", "b5", "b6"]


def test_select_balanced_keyframes_handles_uneven_and_empty_assets():
    selected = select_balanced_keyframes(
        [[], ["a1"], ["b1", "b2", "b3"], ["c1", "c2"]]
    )

    assert selected == ["a1", "b1", "c1", "b2", "c2", "b3"]


def test_select_balanced_keyframes_preserves_single_asset_order():
    assert select_balanced_keyframes([["a1", "a2", "a3"]]) == [
        "a1", "a2", "a3"
    ]


def test_select_balanced_keyframes_returns_empty_for_no_frames():
    assert select_balanced_keyframes([[], []]) == []


@pytest.mark.parametrize("max_frames", [0, 7, -1, True, 2.5])
def test_select_balanced_keyframes_rejects_invalid_budget(max_frames):
    with pytest.raises(ValueError):
        select_balanced_keyframes([["a1"]], max_frames=max_frames)
