"""
resolution.py - maps each segmented unit to one vocab ID, then checks the IDs
(PRD §VIII.C steps 5-6).

Pure: plain data in, plain data out. The one model call it depends on (which reading
does the passage use?) is made by generation.py in between assign_ids() and
apply_choices().
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass

from backend.schemas import VocabTriple


class InvalidChoicesError(Exception):
    """Raised when the model's option numbers don't fit the questions asked."""


@dataclass(frozen=True)
class AmbiguousUnit:
    """A unit whose reading depends on context."""

    position: int  # index into the segmented passage
    options: tuple[VocabTriple, ...]  # every HSK reading, ascending vocab_id


def assign_ids(
    units: list[str],
    hsk_index: Mapping[str, tuple[VocabTriple, ...]],
    eligible_ids: Collection[int],
) -> tuple[dict[int, int], list[AmbiguousUnit]]:
    """Resolves every unit that doesn't need context.
    Returns position -> vocab ID, plus the units that do. Punctuation is skipped."""
    resolved: dict[int, int] = {}
    ambiguous: list[AmbiguousUnit] = []

    for position, unit in enumerate(units):
        candidates = hsk_index.get(unit)
        if candidates is None:
            continue

        eligible = [c for c in candidates if c.vocab_id in eligible_ids]
        same_pinyin = len({c.pinyin for c in candidates}) == 1

        if len(candidates) == 1:
            resolved[position] = candidates[0].vocab_id
        # only the part of speech differs, so the answer key can't be wrong
        elif same_pinyin and len(eligible) == 1:
            resolved[position] = eligible[0].vocab_id
        # options are ALL readings, not just eligible ones: hiding some would force
        # an unseen reading into a known one and produce a wrong answer key
        else:
            options = tuple(sorted(candidates, key=lambda c: c.vocab_id))
            ambiguous.append(AmbiguousUnit(position, options))

    return resolved, ambiguous


def apply_choices(
    resolved: dict[int, int], ambiguous: list[AmbiguousUnit], choices: list[int]
) -> list[int]:
    """Turns 1-based option numbers into vocab IDs. Returns all IDs in passage order."""
    if len(choices) != len(ambiguous):
        raise InvalidChoicesError(
            f"expected {len(ambiguous)} choices, got {len(choices)}"
        )

    all_ids = dict(resolved)
    for unit, choice in zip(ambiguous, choices, strict=True):
        if not 1 <= choice <= len(unit.options):
            raise InvalidChoicesError(
                f"option {choice} doesn't exist (1-{len(unit.options)})"
            )
        all_ids[unit.position] = unit.options[choice - 1].vocab_id

    return [all_ids[position] for position in sorted(all_ids)]


def find_problems(
    vocab_ids: list[int],
    eligible_ids: Collection[int],
    frontier_ids: Collection[int],
    frontier_min: int,
) -> list[str]:
    """ID-level checks. Returns every problem found; an empty list means valid."""
    problems = []

    unseen = sorted({i for i in vocab_ids if i not in eligible_ids})
    if unseen:
        problems.append(f"unseen readings, vocab IDs {unseen}")

    frontier_used = len({i for i in vocab_ids if i in frontier_ids})
    if frontier_used < frontier_min:
        problems.append(f"only {frontier_used} of {frontier_min} frontier words used")

    return problems
