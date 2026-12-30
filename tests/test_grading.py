"""
To Test:
- entire grading orchestrator (grade()) - return values, UserVocab writes (both the
  4 hardcoded EX_VOCAB_UNIT_LIST entries AND any propagated standalone-character
  demotions), and Appearances writes.
- uses an in-memory SQLite DB per test (via monkeypatch), never the real moxie.db.
- sub-functionality (levenshtein(), csm(), find_ind_chars_demote()) already has its
  own dedicated test files - this file is only about grade()'s wiring.

NOTE: grade() always grades against the same hardcoded EX_VOCAB_UNIT_LIST
(我/是/中国/人, vocab_ids 1-4, 5 characters total) - there's no way to swap in a
different vocabulary per scenario. Scenario variation comes entirely from the
user_passage string and the starting DB state you seed beforehand.
"""

from datetime import datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend.csm import CSMUpdate, csm
from backend.grading import (
    PassageAlreadyGradedError,
    PassageNotFoundError,
    PassageUserIDMismatchError,
    UserPassageLenError,
    fetch_passage,
    grade,
)
from backend.models import (
    Appearances,
    Base,
    HskVocabulary,
    Passages,
    PassageState,
    Users,
    UserVocab,
)
from backend.schemas import PinyinError, StatusTier, VocabUnit

PASSAGE_ID = 1
USER_ID = 1
TEST_TIMESTAMP = datetime(2026, 1, 1, 12, 0, 0)


# ---------------
# Isolated DB Fixture
# ---------------
@pytest.fixture
def test_session_factory(monkeypatch):
    """Points grade() at a throwaway in-memory DB instead of moxie.db. grade() opens the
    one session that its whole call chain (grading.py + csm.py) shares."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    TestSessionLocal = sessionmaker(bind=engine)
    monkeypatch.setattr("backend.grading.SessionLocal", TestSessionLocal)
    return TestSessionLocal


# ---------------
# Grading Orchestrator (grade)
# ---------------
# A) Testing Scenarios

# --- Scenario 1: passage too short ---
user_passage_1 = "wo3 shi4 zhong1"  # only 3 of the 5 required tokens
answer_key_1 = "1,2,3,4"
starting_user_vocab_rows_1 = [
    (1, StatusTier.FAMILIAR, 0),
    (2, StatusTier.LEARNING, 1),
    (3, StatusTier.SOLID, 2),
    (4, StatusTier.MASTERED, 0),
]
starting_hsk_vocab_rows_1 = [
    (1, "我", "wo3", 1, "-"),
    (2, "是", "shi4", 1, "-"),
    (3, "中国", "zhong1guo2", 1, "-"),
    (4, "人", "ren2", 1, "-"),
]
expected_exception_1 = UserPassageLenError

# --- Scenario 2: passage too long ---
user_passage_2 = "wo3 shi4 zhong1 guo2 ren2 extra1"  # 6 tokens, only 5 expected
answer_key_2 = "1,2,3,4"
starting_user_vocab_rows_2 = [
    (1, StatusTier.FAMILIAR, 0),
    (2, StatusTier.LEARNING, 1),
    (3, StatusTier.SOLID, 2),
    (4, StatusTier.MASTERED, 0),
]
starting_hsk_vocab_rows_2 = [
    (1, "我", "wo3", 1, "-"),
    (2, "是", "shi4", 1, "-"),
    (3, "中国", "zhong1guo2", 1, "-"),
    (4, "人", "ren2", 1, "-"),
]
expected_exception_2 = UserPassageLenError

# --- Scenario 3: no promotions/demotions - everything correct, but no tier hits its ceiling ---
user_passage_3 = "wo3 shi4 zhong1 guo2 ren2"  # fully correct
answer_key_3 = "1,2,3,4"
starting_user_vocab_rows_3 = [
    # (vocab_id, status_tier, points) - each one at least 1 point below its ceiling
    (1, StatusTier.FAMILIAR, 0),  # ceiling 3, +1 -> 1
    (2, StatusTier.LEARNING, 1),  # ceiling 3, +1 -> 2
    (3, StatusTier.SOLID, 2),  # ceiling 5, +1 -> 3
    (4, StatusTier.MASTERED, 0),  # ceiling infinite, never promotes further
]
starting_hsk_vocab_rows_3 = [
    (1, "我", "wo3", 1, "-"),
    (2, "是", "shi4", 1, "-"),
    (3, "中国", "zhong1guo2", 1, "-"),
    (4, "人", "ren2", 1, "-"),
]
expected_exception_3 = None
expected_vocab_error_list_3 = [
    VocabUnit(
        vocab_id=1, chars=("我",), pinyin=("wo3",), error_type=(PinyinError.CORRECT,)
    ),
    VocabUnit(
        vocab_id=2, chars=("是",), pinyin=("shi4",), error_type=(PinyinError.CORRECT,)
    ),
    VocabUnit(
        vocab_id=3,
        chars=("中", "国"),
        pinyin=("zhong1", "guo2"),
        error_type=(PinyinError.CORRECT, PinyinError.CORRECT),
    ),
    VocabUnit(
        vocab_id=4, chars=("人",), pinyin=("ren2",), error_type=(PinyinError.CORRECT,)
    ),
]
expected_promo_demo_3 = {}
expected_final_uservocab_rows_3 = [
    (1, StatusTier.FAMILIAR, 1),
    (2, StatusTier.LEARNING, 2),
    (3, StatusTier.SOLID, 3),
    (4, StatusTier.MASTERED, 1),
]
expected_appearances_rows_3 = [
    (1, USER_ID, PASSAGE_ID, 1, TEST_TIMESTAMP),
    (2, USER_ID, PASSAGE_ID, 1, TEST_TIMESTAMP),
    (3, USER_ID, PASSAGE_ID, 1, TEST_TIMESTAMP),
    (4, USER_ID, PASSAGE_ID, 1, TEST_TIMESTAMP),
]

# --- Scenario 4: mix of promotions, demotions, and a plain streak increase ---
# 我 (wo3): correct, hits its ceiling -> promotes
# 是 (shi4): severe error ("ge4") -> demotes
# 中国 (zhong1/guo2): 中 correct, 国 severe error ("bu2") -> unit demotes,
#     AND 国's own standalone char (seeded separately below) should also demote
# 人 (ren2): correct, doesn't hit its ceiling -> streak increase only, no promotion
user_passage_4 = "wo3 ge4 zhong1 bu2 ren2"
answer_key_4 = "1,2,3,4"
starting_user_vocab_rows_4 = [
    (1, StatusTier.FAMILIAR, 2),  # ceiling 3, +1 -> 3 -> promote to SOLID
    (2, StatusTier.FAMILIAR, 1),  # severe -> demote to LEARNING
    (3, StatusTier.SOLID, 3),  # severe (worst of the two chars) -> demote to FAMILIAR
    (4, StatusTier.LEARNING, 1),  # ceiling 3, +1 -> 2, stays LEARNING
    (11, StatusTier.FAMILIAR, 2),  # standalone "国" - severe -> demote to LEARNING
]
starting_hsk_vocab_rows_4 = [
    # (vocab_id, simp_man_word, pinyin) - standalone entry for 国, separate from
    # vocab_id=3's compound "中国" entry, so find_ind_chars_demote has something to match
    (1, "我", "wo3", 1, "-"),
    (2, "是", "shi4", 1, "-"),
    (3, "中国", "Zhong1Guo2", 1, "-"),
    (4, "人", "ren2", 1, "-"),
    (11, "国", "guo2", 1, "-"),
]
expected_exception_4 = None
expected_vocab_error_list_4 = [
    VocabUnit(
        vocab_id=1, chars=("我",), pinyin=("wo3",), error_type=(PinyinError.CORRECT,)
    ),
    VocabUnit(
        vocab_id=2, chars=("是",), pinyin=("shi4",), error_type=(PinyinError.FORGOT,)
    ),
    VocabUnit(
        vocab_id=3,
        chars=("中", "国"),
        pinyin=("zhong1", "guo2"),
        error_type=(PinyinError.CORRECT, PinyinError.FORGOT),
    ),
    VocabUnit(
        vocab_id=4, chars=("人",), pinyin=("ren2",), error_type=(PinyinError.CORRECT,)
    ),
]
expected_promo_demo_4 = {
    1: CSMUpdate(
        char=("我",),
        error_type=0,
        initial_status=StatusTier.FAMILIAR,
        final_status=StatusTier.SOLID,
        final_points=0,
    ),
    2: CSMUpdate(
        char=("是",),
        error_type=PinyinError.FORGOT,
        initial_status=StatusTier.FAMILIAR,
        final_status=StatusTier.LEARNING,
        final_points=2,
    ),
    3: CSMUpdate(
        char=("中", "国"),
        error_type=PinyinError.FORGOT,
        initial_status=StatusTier.SOLID,
        final_status=StatusTier.FAMILIAR,
        final_points=1,
    ),
    11: CSMUpdate(
        char=("国",),
        error_type=PinyinError.FORGOT,
        initial_status=StatusTier.FAMILIAR,
        final_status=StatusTier.LEARNING,
        final_points=2,
    ),
}
expected_final_uservocab_rows_4 = [
    (1, StatusTier.SOLID, 0),
    (2, StatusTier.LEARNING, 2),
    (3, StatusTier.FAMILIAR, 1),
    (4, StatusTier.LEARNING, 2),
    (11, StatusTier.LEARNING, 2),
]
expected_appearances_rows_4 = [
    (1, USER_ID, PASSAGE_ID, 1, TEST_TIMESTAMP),
    (2, USER_ID, PASSAGE_ID, 0, TEST_TIMESTAMP),
    (3, USER_ID, PASSAGE_ID, 0.5, TEST_TIMESTAMP),
    (4, USER_ID, PASSAGE_ID, 1, TEST_TIMESTAMP),
]


# B) Parametrization
@pytest.mark.parametrize(
    "user_passage, answer_key, starting_user_vocab_rows, starting_hsk_vocab_rows, expected_exception, "
    "expected_vocab_error_list, expected_promo_demo, expected_final_uservocab_rows, expected_appearances_rows",
    [
        pytest.param(
            user_passage_1,
            answer_key_1,
            starting_user_vocab_rows_1,
            starting_hsk_vocab_rows_1,
            expected_exception_1,
            None,
            None,
            None,
            None,
            id="passage too short",
        ),
        pytest.param(
            user_passage_2,
            answer_key_2,
            starting_user_vocab_rows_2,
            starting_hsk_vocab_rows_2,
            expected_exception_2,
            None,
            None,
            None,
            None,
            id="passage too long",
        ),
        pytest.param(
            user_passage_3,
            answer_key_3,
            starting_user_vocab_rows_3,
            starting_hsk_vocab_rows_3,
            expected_exception_3,
            expected_vocab_error_list_3,
            expected_promo_demo_3,
            expected_final_uservocab_rows_3,
            expected_appearances_rows_3,
            id="no promo/demo - updates still happen",
        ),
        pytest.param(
            user_passage_4,
            answer_key_4,
            starting_user_vocab_rows_4,
            starting_hsk_vocab_rows_4,
            expected_exception_4,
            expected_vocab_error_list_4,
            expected_promo_demo_4,
            expected_final_uservocab_rows_4,
            expected_appearances_rows_4,
            id="mix of promo/demo/streak-increase",
        ),
    ],
)

# C) Function Call
def test_grade_full_pipe(
    test_session_factory,
    user_passage,
    answer_key,
    starting_user_vocab_rows,
    starting_hsk_vocab_rows,
    expected_exception,
    expected_vocab_error_list,
    expected_promo_demo,
    expected_final_uservocab_rows,
    expected_appearances_rows,
):
    # TODO:
    # (1) seed `starting_hsk_vocab_rows` and `starting_user_vocab_rows` into the isolated
    #     DB via test_session_factory (a Users row + one UserVocab row per tuple, plus
    #     one HskVocabulary row per tuple), commit. Note scenarios 1/2 have nothing to seed.
    with test_session_factory() as session:
        hsk_vocab_rows = [
            HskVocabulary(
                vocab_id=vid,
                simp_man_word=chars,
                pinyin=py,
                hsk_level=lvl,
                trad_man_word=trad,
                sense="",  # sense is irrelevant to grading/CSM
            )
            for vid, chars, py, lvl, trad in starting_hsk_vocab_rows
        ]

        new_user = Users(
            user_id=USER_ID,
            user_name="Stephen Dedalus",
            user_email="sdedalus@gmail.com",
            created_time=TEST_TIMESTAMP,
        )

        passage_row = Passages(
            passage_id=PASSAGE_ID,
            user_id=USER_ID,
            state=PassageState.SENT_TO_USER,
            answer_key=answer_key,
        )

        user_vocab_rows = [
            UserVocab(
                user_id=USER_ID,
                vocab_id=vid,
                status_tier=tier,
                points=pts,
                last_encounter_time=TEST_TIMESTAMP,
            )
            for vid, tier, pts in starting_user_vocab_rows
        ]
        session.add(new_user)
        session.add_all(hsk_vocab_rows)
        session.flush()
        session.add_all(user_vocab_rows)
        session.add(passage_row)
        session.commit()

    # (2) if expected_exception is set, assert grade(...) raises it and stop there.
    #     otherwise, call grade(passage_id=PASSAGE_ID, user_passage=user_passage,
    #     user_id=USER_ID, timestamp=TEST_TIMESTAMP) and assert its two return values
    #     against expected_vocab_error_list and expected_promo_demo.
    if expected_exception is not None:
        with pytest.raises(expected_exception):
            grade(PASSAGE_ID, user_passage, USER_ID, TEST_TIMESTAMP)
        pass
    else:
        actual_vocab_error_list, actual_promo_demo = grade(
            PASSAGE_ID, user_passage, USER_ID, TEST_TIMESTAMP
        )
        assert actual_vocab_error_list == expected_vocab_error_list
        assert actual_promo_demo == expected_promo_demo

        # (3) open a FRESH session and re-query every relevant UserVocab row (don't forget
        #     vocab_id=11 in scenario 4) to assert against expected_final_uservocab_rows.
        # (4) re-query Appearances rows (filtered by passage_id/user_id) to assert against
        #     expected_appearances_rows.
        with test_session_factory() as session:
            uservocab_rows = select(
                UserVocab.vocab_id, UserVocab.status_tier, UserVocab.points
            ).where(
                UserVocab.user_id == USER_ID, UserVocab.vocab_id.in_({1, 2, 3, 4, 11})
            )

            actual_uservocab_rows = session.execute(uservocab_rows).tuples().all()
            assert expected_final_uservocab_rows == actual_uservocab_rows

            appearance_rows = select(
                Appearances.vocab_id,
                Appearances.user_id,
                Appearances.passage_id,
                Appearances.memory_score,
                Appearances.timestamp,
            ).where(
                Appearances.user_id == USER_ID,
                Appearances.passage_id == PASSAGE_ID,
                Appearances.vocab_id.in_({1, 2, 3, 4}),
            )

            actual_appearances_rows = session.execute(appearance_rows).tuples().all()
            assert expected_appearances_rows == actual_appearances_rows


# ---------------
# Passage Fetch (fetch_passage)
# ---------------
# A) Testing Scenarios
# Each scenario seeds Users + Passages rows only - fetch_passage() should raise before
# answer_key is ever read, so no HskVocabulary/UserVocab rows are needed.
#   starting_users_rows:   (user_id, user_name, user_email)
#   starting_passage_rows: (passage_id, user_id, state, answer_key)
OTHER_USER_ID = 2

# --- Scenario 1: no passage exists w/ the requested passage_id ---
# a different passage (id 1) DOES exist, so this checks lookup-by-id, not just "table empty"
starting_users_rows_f1 = [
    (USER_ID, "Stephen Dedalus", "sdedalus@gmail.com"),
]
starting_passage_rows_f1 = [
    (1, USER_ID, PassageState.SENT_TO_USER, "1,2,3,4"),
]
requested_passage_id_f1 = 99
requested_user_id_f1 = USER_ID
expected_exception_f1 = PassageNotFoundError

# --- Scenario 2: passage exists, but belongs to a different user ---
starting_users_rows_f2 = [
    (USER_ID, "Stephen Dedalus", "sdedalus@gmail.com"),
    (OTHER_USER_ID, "Leopold Bloom", "lbloom@gmail.com"),
]
starting_passage_rows_f2 = [
    (PASSAGE_ID, OTHER_USER_ID, PassageState.SENT_TO_USER, "1,2,3,4"),
]
requested_passage_id_f2 = PASSAGE_ID
requested_user_id_f2 = USER_ID
expected_exception_f2 = PassageUserIDMismatchError

# --- Scenario 3: passage exists, right user, but already graded ---
# seeded directly as GRADED (simulates a prior submission without running grade() twice)
starting_users_rows_f3 = [
    (USER_ID, "Stephen Dedalus", "sdedalus@gmail.com"),
]
starting_passage_rows_f3 = [
    (PASSAGE_ID, USER_ID, PassageState.GRADED, "1,2,3,4"),
]
requested_passage_id_f3 = PASSAGE_ID
requested_user_id_f3 = USER_ID
expected_exception_f3 = PassageAlreadyGradedError


# B) Parametrization
@pytest.mark.parametrize(
    "starting_users_rows, starting_passage_rows, requested_passage_id, "
    "requested_user_id, expected_exception",
    [
        pytest.param(
            starting_users_rows_f1,
            starting_passage_rows_f1,
            requested_passage_id_f1,
            requested_user_id_f1,
            expected_exception_f1,
            id="passage not found",
        ),
        pytest.param(
            starting_users_rows_f2,
            starting_passage_rows_f2,
            requested_passage_id_f2,
            requested_user_id_f2,
            expected_exception_f2,
            id="passage belongs to different user",
        ),
        pytest.param(
            starting_users_rows_f3,
            starting_passage_rows_f3,
            requested_passage_id_f3,
            requested_user_id_f3,
            expected_exception_f3,
            id="passage already graded",
        ),
    ],
)

# C) Function Call
def test_fetch_passage_errors(
    test_session_factory,
    starting_users_rows,
    starting_passage_rows,
    requested_passage_id,
    requested_user_id,
    expected_exception,
):
    with test_session_factory() as session:
        user_rows = [
            Users(
                user_id=uid,
                user_name=name,
                user_email=email,
                created_time=TEST_TIMESTAMP,
            )
            for uid, name, email in starting_users_rows
        ]

        passage_rows = [
            Passages(passage_id=pid, user_id=uid, state=state, answer_key=key)
            for pid, uid, state, key in starting_passage_rows
        ]

        session.add_all(user_rows)
        session.flush()
        session.add_all(passage_rows)
        session.commit()

    with pytest.raises(expected_exception):
        with test_session_factory() as session:
            fetch_passage(session, requested_passage_id, requested_user_id)


# ---------------
# Compound -> Character Appearances (PRD §VII)
# ---------------
# A character MISSED inside a compound is logged when it is also a standalone vocab unit
# with the same pinyin that the user has already seen. Correct characters are not logged:
# recognizing one in context isn't evidence of knowing it alone.
# Correct = 1, slight = 0.5, severe = 0.
@pytest.mark.parametrize(
    "answer_key, user_passage, guo_tier, guo_pinyin, expected_scores",
    [
        pytest.param(
            "1",
            "zhong1 guo2",
            StatusTier.FAMILIAR,
            "guo2",
            {1: 1},
            id="correct char not logged",
        ),
        pytest.param(
            "1",
            "zhong1 bu2",
            StatusTier.FAMILIAR,
            "guo2",
            {1: 0.5, 2: 0},
            id="wrong char logged",
        ),
        pytest.param(
            "1",
            "zhong1 bu2",
            StatusTier.NOT_ENCOUNTERED,
            "guo2",
            {1: 0.5},
            id="unseen char not logged",
        ),
        pytest.param(
            "1",
            "zhong1 bu2",
            StatusTier.FAMILIAR,
            "guo4",
            {1: 0.5},
            id="different pinyin not logged",
        ),
        pytest.param(
            "1,2",
            "zhong1 bu2 guo2",
            StatusTier.FAMILIAR,
            "guo2",
            {1: 0.5, 2: 0.5},
            id="missed in compound, right alone: one averaged row",
        ),
        pytest.param(
            "1,2",
            "zhong1 guo2 bu2",
            StatusTier.FAMILIAR,
            "guo2",
            {1: 1, 2: 0},
            id="right in compound, missed alone: compound ignored",
        ),
    ],
)
def test_compound_char_appearances(
    test_session_factory,
    answer_key,
    user_passage,
    guo_tier,
    guo_pinyin,
    expected_scores,
):
    with test_session_factory() as session:
        session.add(
            Users(
                user_id=USER_ID,
                user_name="Stephen Dedalus",
                user_email="sdedalus@gmail.com",
                created_time=TEST_TIMESTAMP,
            )
        )
        for vid, word, py in [(1, "中国", "Zhong1guo2"), (2, "国", guo_pinyin)]:
            session.add(
                HskVocabulary(
                    vocab_id=vid,
                    simp_man_word=word,
                    pinyin=py,
                    hsk_level="1",
                    trad_man_word="-",
                    sense="",
                )
            )
        session.flush()
        for vid, tier in [(1, StatusTier.FAMILIAR), (2, guo_tier)]:
            session.add(
                UserVocab(
                    user_id=USER_ID,
                    vocab_id=vid,
                    status_tier=tier,
                    points=0,
                    last_encounter_time=TEST_TIMESTAMP,
                )
            )
        session.add(
            Passages(
                passage_id=PASSAGE_ID,
                user_id=USER_ID,
                state=PassageState.SENT_TO_USER,
                answer_key=answer_key,
            )
        )
        session.commit()

    grade(PASSAGE_ID, user_passage, USER_ID, TEST_TIMESTAMP)

    with test_session_factory() as session:
        rows = session.execute(
            select(Appearances.vocab_id, Appearances.memory_score)
        ).all()
    assert {row.vocab_id: row.memory_score for row in rows} == expected_scores


# ---------------
# All-or-Nothing Grading
# ---------------
@pytest.fixture
def one_word_passage(test_session_factory):
    """An ungraded passage: just 我, currently Familiar +2 (one correct answer from Solid)."""
    with test_session_factory.begin() as session:
        session.add(
            Users(
                user_id=USER_ID,
                user_name="Stephen Dedalus",
                user_email="sdedalus@gmail.com",
                created_time=TEST_TIMESTAMP,
            )
        )
        session.add(
            HskVocabulary(
                vocab_id=1,
                simp_man_word="我",
                pinyin="wo3",
                hsk_level="1",
                trad_man_word="-",
                sense="",
            )
        )
        session.flush()
        session.add(
            UserVocab(
                user_id=USER_ID,
                vocab_id=1,
                status_tier=StatusTier.FAMILIAR,
                points=2,
                last_encounter_time=TEST_TIMESTAMP,
            )
        )
        session.add(
            Passages(
                passage_id=PASSAGE_ID,
                user_id=USER_ID,
                state=PassageState.SENT_TO_USER,
                answer_key="1",
            )
        )
    return test_session_factory


def _state(s_maker):
    with s_maker() as session:
        word = session.get(UserVocab, (USER_ID, 1))
        return (
            session.get(Passages, PASSAGE_ID).state,
            word.status_tier,
            word.points,
            len(session.scalars(select(Appearances)).all()),
        )


def test_crash_partway_saves_nothing_and_can_be_resubmitted(
    one_word_passage, monkeypatch
):
    def csm_then_crash(*args):
        csm(*args)
        raise RuntimeError("crash after every write")

    before = _state(one_word_passage)
    with monkeypatch.context() as patch:
        patch.setattr("backend.grading.csm", csm_then_crash)
        with pytest.raises(RuntimeError):
            grade(PASSAGE_ID, "wo3", USER_ID, TEST_TIMESTAMP)
    assert _state(one_word_passage) == before

    grade(PASSAGE_ID, "wo3", USER_ID, TEST_TIMESTAMP)
    assert _state(one_word_passage) == (PassageState.GRADED, StatusTier.SOLID, 0, 1)


def test_simultaneous_second_submission_changes_nothing(one_word_passage, monkeypatch):
    # the second submission read the passage before the first one finished
    monkeypatch.setattr("backend.grading.fetch_passage", lambda *args: "1")
    grade(PASSAGE_ID, "wo3", USER_ID, TEST_TIMESTAMP)
    after_first = _state(one_word_passage)
    with pytest.raises(PassageAlreadyGradedError):
        grade(PASSAGE_ID, "wo3", USER_ID, TEST_TIMESTAMP)
    assert _state(one_word_passage) == after_first
