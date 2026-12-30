"""
seed.py
- populates hsk_vocab table (ONCE, EVER) from HSK_VOCAB (hsk_vocab.py)
    - we treat data/hsk30.txt as the GROUND TRUTH for the vocab
- populates users w/ new user whenever necessary
- populates user_vocab linking user_id to all prev encountered vocab_id from hsk_vocab table

IMPORTANT: all above is done ONCE in PoC phase.
"""

import os
from datetime import datetime

from dotenv import load_dotenv

from backend.models import HskVocabulary, StatusTier, Users, UserVocab
from data.db import DB_PATH, SessionLocal, create_tables
from data.hsk_vocab import HSK_VOCAB

load_dotenv()

BASELINE_HSK_LEVEL = 3  # e.g. 4 - see level_rank() below re: "7-9" band
USER_NAME = os.getenv("USER_NAME")
USER_EMAIL = os.getenv("USER_EMAIL")


class AlreadySeededError(Exception):
    """Raised when the DB already holds a vocabulary list or a user."""


# -------------------
# Full Seed Pipeline
# -------------------
def seed_all(baseline_level, user_name, user_email):
    """Fills an empty DB. One transaction, so a crash partway leaves it empty, not half-seeded."""
    create_tables()
    with SessionLocal.begin() as session:
        if session.query(HskVocabulary).first() or session.query(Users).first():
            raise AlreadySeededError
        seed_hsk_vocab(session)
        user = seed_user(session, user_name, user_email)
        calibrate_user_vocab(session, user, baseline_level)


# -------------------
# Callees
# -------------------
def level_rank(hsk_level):
    """
    Converts an hsk_level string into a comparable integer.
    Most levels are plain digits ("1".."6"). The HSK 3.0 "advanced" band is
    stored as the literal string "7-9" (see hsk30.txt) rather than a single
    level - there is no single correct integer for it.
    """
    return int(hsk_level.split("-")[0])


def dedupe_senses(entries):
    """
    Collapses entries that share the same pinyin and differ only on sense (pos).
    Within each same-pinyin group:
        1. blank-sense entries are dropped if a non-blank one exists
        2. among entries with the SAME sense, only the lowest HSK level is kept
    Entries with a unique pinyin are untouched (blank sense included).
    """
    by_pinyin = {}
    for entry in entries:
        by_pinyin.setdefault(entry.pinyin, []).append(entry)

    kept = []
    for group in by_pinyin.values():
        if len(group) > 1 and any(e.pos for e in group):
            group = [e for e in group if e.pos]

        lowest_by_sense = {}
        for entry in group:
            current = lowest_by_sense.get(entry.pos)
            if current is None or level_rank(entry.level) < level_rank(current.level):
                lowest_by_sense[entry.pos] = entry
        kept.extend(lowest_by_sense.values())
    return kept


def seed_hsk_vocab(session, vocab_dict=HSK_VOCAB):
    """One row per (word, reading, sense) triple already parsed into HSK_VOCAB."""
    for word, entries in vocab_dict.items():
        # go through individual HskEntrys, collapsing sense-only duplicates first
        for entry in dedupe_senses(entries):
            session.add(
                HskVocabulary(
                    simp_man_word=word,
                    pinyin=entry.pinyin,
                    hsk_level=entry.level,
                    trad_man_word=entry.traditional,
                    sense=entry.pos,  # part of speech; "" when hsk30.txt leaves it blank
                )
            )
    session.flush()


def seed_user(session, user_name, user_email):
    """Phase 1 is single-user - this only ever needs to run once."""
    user = Users(
        user_name=user_name,
        user_email=user_email,
        created_time=datetime.now(),
    )
    session.add(user)
    session.flush()
    return user


def calibrate_user_vocab(session, user, baseline_level):
    """
    Baseline calibration per PRD Section VII/XII:
        level below baseline  -> Familiar
        level at baseline     -> Learning
        level above baseline  -> Not Encountered
    Every hsk_vocab row gets a user_vocab row (including Not Encountered -
    deliberate choice, see conversation history for the tradeoff).
    last_encounter_time is seeded to the calibration timestamp itself, per
    Section VII ("last interaction takes the timestamp of calibration").
    """
    calibration_time = datetime.now()
    all_vocab = session.query(HskVocabulary).all()

    for vocab in all_vocab:
        rank = level_rank(vocab.hsk_level)
        if rank < baseline_level:
            tier = StatusTier.FAMILIAR
        elif rank == baseline_level:
            tier = StatusTier.LEARNING
        else:
            tier = StatusTier.NOT_ENCOUNTERED

        session.add(
            UserVocab(
                user_id=user.user_id,
                vocab_id=vocab.vocab_id,
                status_tier=tier,
                points=0,
                last_encounter_time=calibration_time,
            )
        )


if __name__ == "__main__":
    if not USER_NAME:
        raise SystemExit(
            "USER_NAME has not been set in .env. Copy .env.example to .env and fill it in."
        )
    if not USER_EMAIL:
        raise SystemExit(
            "USER_EMAIL has not been set in .env. Copy .env.example to .env and fill it in."
        )

    try:
        seed_all(BASELINE_HSK_LEVEL, USER_NAME, USER_EMAIL)
    except AlreadySeededError:
        raise SystemExit(
            f"{DB_PATH} is already seeded, so nothing was changed. To start over, move or "
            "delete that file (it holds all your progress), then run this again."
        ) from None
