"""
FUNCTIONALITY: FPG orchestrator.
    1. computes recency scores & picks frontier words (DB - read)
    2. builds the prompt and generates a passage by calling llm.py
    3. segments the passage & resolves every unit to a vocab ID; retries once if invalid
    4. writes to passages table (DB - write)
"""

import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from math import exp
from random import choice, random
from types import MappingProxyType

import anthropic
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from backend import llm
from backend.models import (
    Appearances,
    HskVocabulary,
    Passages,
    PassageState,
    UserVocab,
)
from backend.resolution import (
    InvalidChoicesError,
    apply_choices,
    assign_ids,
    find_problems,
)
from backend.schemas import ClaudeVocabTriple, RecencyScore, StatusTier, VocabTriple
from backend.segmenter import (
    HallucinatedWordsError,
    NotEncounteredWordsError,
    segment_passage,
)
from data.db import SessionLocal

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 2  # one passage, then one fresh retry (PRD §VIII.C)

HIST_MEM_WEIGHT = 0.8
DENSITY_PASSAGE_WINDOW = 50

LEARNING_WORDS_MAX = 25
FRONTIER_ALLOWANCE = {
    (30, 50): (4, 5),
    (50, 100): (8, 10),
    (100, 150): (12, 15),
    (150, 250): (15, 20),
}

# most new words introduced per passage, by passage length (PRD §VIII)
NEW_WORDS_MAX = {
    (30, 50): 1,
    (50, 100): 2,
    (100, 150): 3,
    (150, 250): 4,
}

TIME_PRESSURE_LAMBDAS = {
    StatusTier.LEARNING: 1,
    StatusTier.FAMILIAR: 0.5,
    StatusTier.SOLID: 0.25,
    StatusTier.MASTERED: 0.125,
}


class InvalidPassageError(Exception):
    """Raised when a segmented passage fails the ID-level checks."""


class PassageGenerationError(Exception):
    """Raised when every attempt at generating a passage failed validation."""


class IdNotFoundError(Exception):
    """Exception raised when any function encounters caller-given vocab ID that DNE in the DB."""

    def __init__(self, unknown_id, message="A passed ID was not found"):
        super().__init__(message)
        self.unknown_id = unknown_id


# static char -> ID, py, sense triple
@cache
def load_hsk_triples_dict(s_maker: sessionmaker):
    """Parses DB as ground-truth HSK Vocab; generates static word -> readings (VocabTriples) dict."""
    hsk_triples_dict = {}

    # parse HskVocabulary table
    with s_maker() as session:
        stmt = select(HskVocabulary).order_by(HskVocabulary.vocab_id)
        hsk_rows = session.scalars(stmt).all()

        # add a row for each hsk unit
        for unit in hsk_rows:
            new_triple = VocabTriple(
                vocab_id=unit.vocab_id, pinyin=unit.pinyin, sense=unit.sense
            )
            # add to the KV-pair w/ key = the chars
            if unit.simp_man_word in hsk_triples_dict:
                hsk_triples_dict[unit.simp_man_word] += (new_triple,)
            else:
                hsk_triples_dict[unit.simp_man_word] = (new_triple,)

    hsk_triples_dict = MappingProxyType(hsk_triples_dict)

    return hsk_triples_dict


# ----------------------
# FPG Orchestrator
# ----------------------
@dataclass
class GeneratedPassage:
    """Everything the frontend needs to show a new passage. Never includes the answer key."""

    passage_id: int
    rendered_text: str
    char_count: int
    new_word_hints: dict[str, str]
    # which characters belong to new words, counting from 0 and skipping punctuation
    new_char_positions: list[int]


def fpg_orchestrator(
    passage_len: tuple[int, int],
    user_id: int,
    client: anthropic.Anthropic | None = None,
    s_maker: sessionmaker = SessionLocal,
) -> GeneratedPassage:
    """Selects words, has Claude write a passage, validates it, and saves it with its answer key."""
    client = client or anthropic.Anthropic()
    hsk_triples_dict = load_hsk_triples_dict(s_maker)

    # 1) ID Selection & Recency Scoring
    frontier_min, frontier_max = FRONTIER_ALLOWANCE[passage_len]
    new_ids, frontier, known = get_elligible_ids(
        user_id, datetime.now(), frontier_max, NEW_WORDS_MAX[passage_len], s_maker
    )
    prompt = llm.build_generation_prompt(
        [known[id] for id in sorted(known)],
        [frontier[id] for id in sorted(frontier)],
        passage_len,
        frontier_min,
    )

    # 2) Generate & Validate; a failed passage is thrown away and written from scratch
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            text = llm.generate_passage(client, prompt)
            vocab_ids = resolve_passage(
                client, text, frontier, known, hsk_triples_dict, frontier_min
            )
            break
        except HallucinatedWordsError as e:
            reason = f"non-HSK characters {e.halluc_words_list}"
        except NotEncounteredWordsError as e:
            reason = f"unseen words {e.unlearned_words_list}"
        except (InvalidPassageError, InvalidChoicesError, llm.NoUsableReplyError) as e:
            reason = str(e)
        logger.warning(
            "Passage attempt %d/%d failed: %s", attempt, MAX_ATTEMPTS, reason
        )
    else:
        raise PassageGenerationError(reason)

    # 3) Save & Package
    passage_id = save_passage(user_id, text, vocab_ids, s_maker)
    words = frontier | known
    # the vocab ID behind each character, in passage order
    char_ids = [id for id in vocab_ids for _ in words[id].chars]
    return GeneratedPassage(
        passage_id=passage_id,
        rendered_text=text,
        char_count=len(char_ids),
        new_word_hints={
            words[id].chars: words[id].pinyin for id in vocab_ids if id in new_ids
        },
        new_char_positions=[i for i, id in enumerate(char_ids) if id in new_ids],
    )


def resolve_passage(
    client: anthropic.Anthropic,
    text: str,
    frontier: dict[int, ClaudeVocabTriple],
    known: dict[int, ClaudeVocabTriple],
    hsk_triples_dict: MappingProxyType,
    frontier_min: int,
) -> list[int]:
    """Passage text -> validated vocab IDs in order. Raises if the passage can't be used."""
    eligible_ids = frontier.keys() | known.keys()

    units = segment_passage(text, frontier, known, hsk_triples_dict)
    resolved, ambiguous = assign_ids(units, hsk_triples_dict, eligible_ids)
    choices = llm.resolve_readings(client, units, ambiguous) if ambiguous else []
    vocab_ids = apply_choices(resolved, ambiguous, choices)

    problems = find_problems(vocab_ids, eligible_ids, frontier.keys(), frontier_min)
    if problems:
        raise InvalidPassageError("; ".join(problems))
    return vocab_ids


def save_passage(
    user_id: int, text: str, vocab_ids: list[int], s_maker: sessionmaker
) -> int:
    with s_maker() as session:
        passage = Passages(
            user_id=user_id,
            state=PassageState.SENT_TO_USER,
            answer_key=",".join(map(str, vocab_ids)),
            passage_text=text,
        )
        session.add(passage)
        session.commit()
        return passage.passage_id


# ----------------------
# Recency Score & Frontier Selection
# ----------------------
def get_elligible_ids(
    user_id: int,
    current_time: datetime,
    frontier_max: int,
    new_words_max: int,
    s_maker: sessionmaker,
):
    frontier_triple_dict = {}

    # get frontier allowance, calc # of new words to add, and gen new words set
    new_words_set = get_new_words(user_id, new_words_max, s_maker)
    num_new_words = len(new_words_set)

    # fill new words to frontier_triple dict, if any
    if new_words_set:
        frontier_triple_dict = seed_claude_triples(new_words_set, s_maker)

    # 1) Recency Scores Calculation
    recency_scores: dict[int, RecencyScore] = compute_recency_scores(
        user_id, current_time, s_maker
    )

    # 2) Split Frontier/Other-Encountered IDs
    frontier_ids, other_ids = select_frontier(
        recency_scores, frontier_max - num_new_words
    )

    # 3) Compile Claude-triple dicts
    frontier_dict_not_new = seed_claude_triples(frontier_ids, s_maker)
    other_triple_dict = seed_claude_triples(other_ids, s_maker)
    frontier_triple_dict = frontier_triple_dict | frontier_dict_not_new

    return new_words_set, frontier_triple_dict, other_triple_dict


# ----------------------
# New Word Selection
# ----------------------
def get_new_words(user_id: int, new_words_max: int, s_maker: sessionmaker) -> set:
    """Fetch a set of new words: the Learning deficit, capped at new_words_max."""
    new_words_set = set()

    # count how many learning words for this user
    num_learning_words = 0
    with s_maker() as session:
        num_learning_words_query = (
            select(func.count())
            .select_from(UserVocab)
            .where(
                UserVocab.user_id == user_id,
                UserVocab.status_tier == StatusTier.LEARNING,
            )
        )
        num_learning_words = session.scalar(num_learning_words_query)

    new_word_allowance = LEARNING_WORDS_MAX - num_learning_words

    if new_word_allowance < 1:
        return new_words_set

    # query Not-Encountered words, pick randomly from lowest hsk_level
    all_new_words_dict: dict[int, str] = {}
    with s_maker() as session:
        new_words_query = (
            select(UserVocab.vocab_id, HskVocabulary.hsk_level)
            .join(HskVocabulary, HskVocabulary.vocab_id == UserVocab.vocab_id)
            .where(
                UserVocab.user_id == user_id,
                UserVocab.status_tier == StatusTier.NOT_ENCOUNTERED,
            )
            .order_by(HskVocabulary.hsk_level.asc())
        )
        all_new_words = session.execute(new_words_query).all()
        all_new_words_dict = {row.vocab_id: row.hsk_level for row in all_new_words}

    # randomly pick new words (capped at new_words_max)
    new_words_set = rand_pick_new_words(
        min(new_words_max, new_word_allowance), all_new_words_dict
    )
    return new_words_set


def rand_pick_new_words(num_new_words: int, all_new_words_dict: dict[int, str]):
    """Given dict of IDs->hsk level, randomly picks a set from lowest level."""
    new_words_set = set()
    cpy_new_words_dict = all_new_words_dict.copy()

    # number of new words to add capped at # of new words left (for advanced users)
    for _i in range(min(num_new_words, len(cpy_new_words_dict))):
        # get lowest current level (convert from strs)
        lowest_level = min(
            [int(str_level[0]) for str_level in cpy_new_words_dict.values()]
        )

        # pick random ID from new words by lowest HSK level
        lowest_level_words = [
            vocab_id
            for vocab_id, level in cpy_new_words_dict.items()
            if int(level[0]) == lowest_level
        ]
        chosen_id = choice(lowest_level_words)

        # add it to the set
        new_words_set.add(chosen_id)

        # delete chosen ID from the dict
        del cpy_new_words_dict[chosen_id]
    return new_words_set


# ----------------------
# Recency Score Calculation
# ----------------------
def compute_recency_scores(
    user_id: int, current_time: datetime, s_maker: sessionmaker
) -> dict[int, RecencyScore]:
    """Accesses DB to compile dict[int, RecencyScore] for downstream frontier selection."""
    recency_scores: dict[int, RecencyScore] = {}

    # 1) Time Pressure (parse UserVocab for last encountered time)
    with s_maker() as session:
        # select all encountered units
        stmt = (
            select(UserVocab)
            .filter(
                UserVocab.user_id == user_id,
                UserVocab.status_tier != StatusTier.NOT_ENCOUNTERED,
            )
            .order_by(UserVocab.vocab_id)
        )
        user_vocab_rows = session.scalars(stmt).all()

        for row in user_vocab_rows:
            # time diff as decimal DAYS, from secs
            time_pressure_score = time_pressure(
                row.last_encounter_time, current_time, row.status_tier
            )

            # create KV pair for this vocab in dict & seed time pressure
            recency_scores[row.vocab_id] = RecencyScore(
                time_pressure=time_pressure_score,
                rel_interact_pressure=None,
                hist_memory=None,
                total_score=None,
            )

    # 2) Relative Interaction Pressure (parse Appearances)
    # calculate # of passages ()
    with s_maker() as session:
        # calculate # of passages (cap at 50, or less)
        passage_num_query = select(
            func.count(func.distinct(Appearances.passage_id))
        ).where(Appearances.user_id == user_id)
        total_passages = session.scalar(passage_num_query)
        num_passages = min(DENSITY_PASSAGE_WINDOW, total_passages)

        # get passages IDs for those num_passages most recent
        latest_passage_ids = (
            select(
                Appearances.passage_id,
                func.max(Appearances.timestamp).label("latest_timestamp"),
            )
            .where(Appearances.user_id == user_id)
            .group_by(Appearances.passage_id)
            .order_by(func.max(Appearances.timestamp).desc())
            .limit(num_passages)
            .subquery()
        )

        # count each word's appearances in those passages (1 appearance logged per passage)
        num_appearances_query = (
            select(Appearances.vocab_id, func.count())
            .join(
                latest_passage_ids,
                Appearances.passage_id == latest_passage_ids.c.passage_id,
            )
            .where(Appearances.user_id == user_id)
            .group_by(Appearances.vocab_id)
        )
        num_appearances = dict(session.execute(num_appearances_query).tuples().all())

        for id, score in recency_scores.items():
            score.rel_interact_pressure = rel_interaction(
                num_appearances.get(id, 0), num_passages
            )

    # 3) Historical Memory (Appearances)
    with s_maker() as session:
        # number each word's appearances from newest to oldest, and keep the last 10 (or less)
        ranked = (
            select(
                Appearances.vocab_id,
                Appearances.memory_score,
                func.row_number()
                .over(
                    partition_by=Appearances.vocab_id,
                    order_by=Appearances.timestamp.desc(),
                )
                .label("age_rank"),
            )
            .where(Appearances.user_id == user_id)
            .subquery()
        )
        last_10_query = (
            select(ranked.c.vocab_id, ranked.c.memory_score)
            .where(ranked.c.age_rank <= 10)
            .order_by(ranked.c.vocab_id, ranked.c.age_rank)
        )
        memory_scores = defaultdict(list)
        for vocab_id, memory_score in session.execute(last_10_query):
            memory_scores[vocab_id].append(memory_score)

        for id, score in recency_scores.items():
            score.hist_memory = hist_memory(memory_scores.get(id, []))

    # 4) calculate & input full scores
    for id, score_triple in recency_scores.items():
        recency_scores[id].total_score = float(
            sum(
                [
                    score_triple.time_pressure,
                    score_triple.rel_interact_pressure,
                    score_triple.hist_memory,
                ]
            )
            / 3
        )
    return recency_scores


# ----------------------
# Recency Score Calc Core
# ----------------------
def time_pressure(
    last_encounter_time: datetime, current_time: datetime, status_tier: StatusTier
):
    """Given two datetimes and the current StatusTier of a word, calculates time pressure."""
    if current_time < last_encounter_time:
        return 0

    t_diff = float((current_time - last_encounter_time).total_seconds() / 86400.0)
    t_p = 1 - exp((-1) * TIME_PRESSURE_LAMBDAS[status_tier] * t_diff)
    return t_p


def rel_interaction(num_appearances: int, num_passages: int):
    """Given # of total passages considered & # of appearances, calculates interaction density."""
    appear_percent = float(num_appearances / num_passages) if num_passages > 0 else 0
    rel_interact_score = 1 - appear_percent
    return rel_interact_score


def hist_memory(mem_score_list: list[float]):
    """Given a list of memory scores, calculates the aggregate historical memory.
    Returns review urgency score as the COMPLEMENT of the memory score."""
    if len(mem_score_list) == 0:
        return 0.5

    hist_mem_sum = 0
    weights_sum = 0
    count = 0
    for mem_score in mem_score_list:
        weight = HIST_MEM_WEIGHT**count
        hist_mem_sum += weight * mem_score
        weights_sum += weight
        count += 1

    hist_mem_score = hist_mem_sum / weights_sum
    return 1 - hist_mem_score


# ----------------------
# Frontier Selection
# ----------------------
def select_frontier(
    recency_scores: dict[int, RecencyScore], remaining_frontier_allowance: int
) -> tuple[set, set]:
    """Splits recency score dict into partition of frontier & other encountered IDs."""
    # sort vocab units by recency, descending (ties broken randomly, PRD §VII)
    sorted_recency_dict = dict(
        sorted(
            recency_scores.items(),
            key=lambda item: (item[1].total_score, random()),
            reverse=True,
        )
    )

    # fetch frontier IDs from top of sorted recency dict
    frontier_ids = set()
    if remaining_frontier_allowance > 0:
        frontier_ids = set(
            list(sorted_recency_dict.keys())[:remaining_frontier_allowance]
        )

    # pop frontier from recency dict to compile other IDs
    for id in frontier_ids:
        sorted_recency_dict.pop(id, None)
    other_ids = set(sorted_recency_dict.keys())

    return frontier_ids, other_ids


# ----------------------
# Claude-Format Dict Gen Helper
# ----------------------
def seed_claude_triples(id_set: set, s_maker: sessionmaker):
    """Generically takes set of vocab IDs & generates a dict mapping them to Claude triples by reading HskVocabulary."""
    with s_maker() as session:
        rows = session.execute(
            select(
                HskVocabulary.vocab_id,
                HskVocabulary.simp_man_word,
                HskVocabulary.pinyin,
                HskVocabulary.sense,
            ).where(HskVocabulary.vocab_id.in_(id_set))
        ).all()

    claude_triples_dict = {
        row.vocab_id: ClaudeVocabTriple(
            chars=row.simp_man_word, pinyin=row.pinyin, sense=row.sense
        )
        for row in rows
    }

    # if any ID doesn't exist, raise
    for id in id_set:
        if id not in claude_triples_dict:
            raise IdNotFoundError(id)

    return claude_triples_dict
