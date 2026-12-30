"""
To Test (expected values from PRD §VIII.C steps 5-6):
- assign_ids(): direct, same-pinyin shortcut, queued for the model, all options kept
- apply_choices(): passage order, wrong count, out-of-range number
- find_problems(): unseen reading, distinct frontier count, both reported together
"""

import pytest

from backend.resolution import (
    AmbiguousUnit,
    InvalidChoicesError,
    apply_choices,
    assign_ids,
    find_problems,
)
from backend.schemas import VocabTriple

CHANG = VocabTriple(4, "chang2", "Adj")
ZHANG = VocabTriple(5, "zhang3", "V")
HUI_V = VocabTriple(6, "hui4", "V")
HUI_N = VocabTriple(7, "hui4", "N")
INDEX = {
    "我": (VocabTriple(1, "wo3", "Pron"),),
    "长": (ZHANG, CHANG),
    "会": (HUI_V, HUI_N),
}


def test_assign_ids_direct_and_skips_punctuation():
    assert assign_ids(["我", "，", "我"], INDEX, {1}) == ({0: 1, 2: 1}, [])


def test_assign_ids_same_pinyin_one_eligible():
    assert assign_ids(["会"], INDEX, {7}) == ({0: 7}, [])


def test_assign_ids_same_pinyin_both_eligible_asks():
    assert assign_ids(["会"], INDEX, {6, 7}) == ({}, [AmbiguousUnit(0, (HUI_V, HUI_N))])


def test_assign_ids_offers_unseen_readings_too():
    """很长 with only 长 zhang3 eligible must not be forced into zhang3."""
    assert assign_ids(["长"], INDEX, {5}) == ({}, [AmbiguousUnit(0, (CHANG, ZHANG))])


def test_apply_choices_keeps_passage_order():
    ambiguous = [AmbiguousUnit(1, (CHANG, ZHANG))]
    assert apply_choices({2: 9, 0: 1}, ambiguous, [2]) == [1, 5, 9]


@pytest.mark.parametrize("choices", [[], [1, 1], [0], [3]])
def test_apply_choices_rejects_bad_numbers(choices):
    with pytest.raises(InvalidChoicesError):
        apply_choices({}, [AmbiguousUnit(0, (CHANG, ZHANG))], choices)


@pytest.mark.parametrize(
    "vocab_ids, expected_problems",
    [
        pytest.param([1, 5, 6], 0, id="valid"),
        pytest.param([1, 5, 5], 1, id="repeated frontier word counts once"),
        pytest.param([1, 4, 5, 6], 1, id="unseen reading"),
        pytest.param([1, 4], 2, id="both reported"),
    ],
)
def test_find_problems(vocab_ids, expected_problems):
    problems = find_problems(
        vocab_ids, eligible_ids={1, 5, 6}, frontier_ids={5, 6}, frontier_min=2
    )
    assert len(problems) == expected_problems
