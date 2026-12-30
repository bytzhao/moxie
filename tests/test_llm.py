"""
To Test:
- build_generation_prompt(): both lists present, blank senses omitted (PRD §VIII.C step 2)
"""

from backend.llm import build_generation_prompt
from backend.schemas import ClaudeVocabTriple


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
