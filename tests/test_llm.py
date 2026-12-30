"""
To Test:
- build_generation_prompt(): both lists present, blank senses omitted (PRD §VIII.C step 2)
- build_resolution_prompt(): marks the right occurrence, numbers every option
"""

from backend.llm import build_generation_prompt, build_resolution_prompt
from backend.resolution import AmbiguousUnit
from backend.schemas import ClaudeVocabTriple, VocabTriple


def test_build_generation_prompt():
    prompt = build_generation_prompt(
        known=[
            ClaudeVocabTriple("我", "wo3", "Pron"),
            ClaudeVocabTriple("了", "le0", ""),
        ],
        frontier=[ClaudeVocabTriple("长", "zhang3", "V")],
        passage_len=(50, 100),
        frontier_min=8,
    )

    known_part, frontier_part = prompt.split("LIST 2 - frontier words:\n")
    assert known_part.rstrip().endswith("我 wo3 Pron\n了 le0")
    assert frontier_part == "长 zhang3 V"
    assert "50-100 character" in prompt
    assert "at LEAST 8" in prompt


def test_build_resolution_prompt():
    options = (VocabTriple(4, "chang2", "Adj"), VocabTriple(5, "zhang3", ""))
    prompt = build_resolution_prompt(
        ["长", "大", "，", "很", "长"], [AmbiguousUnit(4, options)]
    )

    assert "1. 长大，很【长】\n   (1) chang2 Adj (2) zhang3" in prompt
