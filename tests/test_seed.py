"""
To Test:
- seed_all(): fills an empty DB, refuses one that is already seeded, leaves nothing behind on a crash
"""

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from backend.models import Base, HskVocabulary, Users, UserVocab
from data import seed


@pytest.fixture
def empty_db(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    s_maker = sessionmaker(bind=engine)
    monkeypatch.setattr(seed, "SessionLocal", s_maker)
    monkeypatch.setattr(seed, "create_tables", lambda: Base.metadata.create_all(engine))
    return s_maker


def _counts(s_maker):
    with s_maker() as session:
        return tuple(
            session.scalar(select(func.count()).select_from(table))
            for table in (HskVocabulary, Users, UserVocab)
        )


def test_second_run_is_refused_and_changes_nothing(empty_db):
    seed.seed_all(3, "Stephen Dedalus", "sdedalus@gmail.com")
    # PRD §XII: 11,091 entries, 4 of them removed as duplicates
    assert _counts(empty_db) == (11087, 1, 11087)

    with pytest.raises(seed.AlreadySeededError):
        seed.seed_all(3, "Stephen Dedalus", "sdedalus@gmail.com")
    assert _counts(empty_db) == (11087, 1, 11087)


def test_crash_partway_leaves_db_empty(empty_db, monkeypatch):
    def crash(*args):
        raise RuntimeError

    monkeypatch.setattr(seed, "calibrate_user_vocab", crash)
    with pytest.raises(RuntimeError):
        seed.seed_all(3, "Stephen Dedalus", "sdedalus@gmail.com")
    assert _counts(empty_db) == (0, 0, 0)
