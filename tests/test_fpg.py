"""
To Test:
- fpg_orchestrator() with Claude's replies faked: saved row + response, retry, giving up
  (PRD §VIII.C steps 4-6, retry), new-word hints, and that the saved key can be graded
- POST /api/fpg: status codes
"""

from datetime import datetime

import anthropic
import pytest
from fastapi.testclient import TestClient

from backend import llm, main
from backend.generation import (
    GeneratedPassage,
    PassageGenerationError,
    fpg_orchestrator,
)
from backend.models import Passages, PassageState, UserVocab
from backend.schemas import StatusTier
from data.hsk_vocab import HskEntry

TOY_WORDS = {
    "我": (HskEntry("wo3", "1", "Pron", "我"),),  # 1
    "很": (HskEntry("hen3", "1", "Adv", "很"),),  # 2
    "长": (
        HskEntry("chang2", "2", "Adj", "長"),
        HskEntry("zhang3", "3", "V", "長"),
    ),  # 3, 4
    "学生": (HskEntry("xue2sheng0", "1", "N", "學生"),),  # 5
    "猫": (HskEntry("mao1", "2", "N", "貓"),),  # 6
    "哲学": (HskEntry("zhe2xue2", "7-9", "N", "哲學"),),  # 7
}
# 猫 (6) is the only word at the lowest unseen level, so it is always the new word
LEARNING_IDS = [1, 2, 3, 5]
UNSEEN_IDS = [4, 6, 7]


@pytest.fixture
def toy_vocab_dict():
    return TOY_WORDS


@pytest.fixture
def s_maker(scratch_s_maker):
    with scratch_s_maker() as session:
        for ids, tier in [
            (LEARNING_IDS, StatusTier.LEARNING),
            (UNSEEN_IDS, StatusTier.NOT_ENCOUNTERED),
        ]:
            for vocab_id in ids:
                session.add(
                    UserVocab(
                        user_id=1,
                        vocab_id=vocab_id,
                        status_tier=tier,
                        points=0,
                        last_encounter_time=datetime(2026, 1, 1),
                    )
                )
        session.commit()
    return scratch_s_maker


@pytest.fixture
def fake_claude(monkeypatch):
    """Queues passages to 'generate'; every ambiguous reading is answered with option 1."""

    def start(*passages, choice=1):
        replies = iter(passages)
        monkeypatch.setattr(llm, "generate_passage", lambda *_: next(replies))
        monkeypatch.setattr(
            llm, "resolve_readings", lambda _c, _u, ambiguous: [choice] * len(ambiguous)
        )

    return start


def run(s_maker):
    return fpg_orchestrator((30, 50), 1, client=object(), s_maker=s_maker)


def saved(s_maker):
    with s_maker() as session:
        return [
            (p.answer_key, p.passage_text, p.state) for p in session.query(Passages)
        ]


def test_valid_passage_is_saved(s_maker, fake_claude):
    fake_claude("我很长，学生！猫")

    assert run(s_maker) == GeneratedPassage(
        passage_id=1,
        rendered_text="我很长，学生！猫",
        char_count=6,
        new_word_hints={"猫": "mao1"},
        new_char_positions=[5],
    )
    assert saved(s_maker) == [
        ("1,2,3,5,6", "我很长，学生！猫", PassageState.SENT_TO_USER)
    ]


def test_new_word_left_out_gives_no_hint(s_maker, fake_claude):
    fake_claude("我很长，学生")
    assert run(s_maker).new_word_hints == {}


@pytest.mark.parametrize(
    "bad_passage",
    [
        pytest.param("我很长，学生哲学", id="unseen word"),
        pytest.param("我很长，学生3", id="non-HSK character"),
        pytest.param("我很长", id="too few frontier words"),
    ],
)
def test_bad_passage_is_replaced_by_a_fresh_one(s_maker, fake_claude, bad_passage):
    fake_claude(bad_passage, "我很长，学生")

    assert run(s_maker).rendered_text == "我很长，学生"
    assert len(saved(s_maker)) == 1


def test_gives_up_after_two_attempts(s_maker, fake_claude):
    fake_claude("哲学", "哲学", "我很长，学生")

    with pytest.raises(PassageGenerationError):
        run(s_maker)
    assert saved(s_maker) == []


def test_unseen_reading_is_rejected(s_maker, fake_claude):
    """长 read as zhang3 (option 2) has never been seen, though chang2 has."""
    fake_claude("我很长，学生猫", "我很长，学生猫", choice=2)

    with pytest.raises(PassageGenerationError, match="unseen readings"):
        run(s_maker)


@pytest.mark.parametrize(
    "error, expected_status",
    [
        (PassageGenerationError("bad"), 502),
        (anthropic.AnthropicError("rejected key"), 503),
    ],
)
def test_route_errors(monkeypatch, error, expected_status):
    def fail(*_):
        raise error

    monkeypatch.setattr(main, "fpg_orchestrator", fail)
    response = TestClient(main.moxie).post("/api/fpg", json={"passage_length": "30-50"})
    assert response.status_code == expected_status


def test_route_rejects_unknown_length():
    response = TestClient(main.moxie).post("/api/fpg", json={"passage_length": "9000"})
    assert response.status_code == 422
