"""
To Test:
- the UI preview works without Claude or a database
- its samples stay consistent with the HSK list, and cover every kind of mistake
"""

import re

import pytest
from fastapi.testclient import TestClient

import backend.generation
import backend.grading
from backend.schemas import PinyinError
from dev.preview import SAMPLES, SCENARIOS, preview
from dev.samples import BY_LENGTH, MISTAKES_ANSWER

client = TestClient(preview)


@pytest.fixture(autouse=True)
def no_claude_or_db(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the preview must not use Claude or the database")

    monkeypatch.setattr("anthropic.Anthropic", refuse)
    monkeypatch.setattr(backend.generation, "SessionLocal", refuse)
    monkeypatch.setattr(backend.grading, "SessionLocal", refuse)


@pytest.mark.parametrize("sample", SAMPLES)
def test_every_character_has_pinyin(sample):
    # a word missing from the HSK list would be dropped as if it were punctuation
    assert len(sample.answer()) == len(re.findall(r"[一-鿿]", sample.text))


@pytest.mark.parametrize("name", SCENARIOS)
def test_scenarios_open(name):
    assert client.get(f"/preview/{name}").status_code == 200


@pytest.mark.parametrize("length", BY_LENGTH)
def test_generate_then_submit(length):
    passage = client.post("/api/fpg", json={"passage_length": length}).json()
    low, high = map(int, length.split("-"))
    assert low <= passage["char_count"] <= high

    answer = " ".join(BY_LENGTH[length].answer())
    grade = client.post(
        "/api/grade",
        json={"passage_id": passage["passage_id"], "user_passage": answer},
    ).json()
    assert {e for u in grade["vocab_error_list"] for e in u["error_type"]} == {0}


def test_mistakes_sample_shows_every_kind():
    grade = client.post(
        "/api/grade",
        json={"passage_id": len(SAMPLES) - 1, "user_passage": MISTAKES_ANSWER},
    ).json()
    shown = {e for u in grade["vocab_error_list"] for e in u["error_type"]}
    assert shown == set(PinyinError)
