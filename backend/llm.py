"""
llm.py - Claude transport + prompt templates for passage generation (PRD §VIII.C, §XIV).

Takes plain data in and returns plain data out. Knows nothing about validation rules.
"""

import json
import logging

import anthropic

from backend.resolution import AmbiguousUnit
from backend.schemas import ClaudeVocabTriple

logger = logging.getLogger(__name__)

MODEL = "claude-sonnet-5-6"
EFFORT = "medium"
MAX_TOKENS = 16000  # includes the model's thinking, not just the passage
RESOLUTION_EFFORT = "low"


class NoUsableReplyError(Exception):
    """Raised when a request succeeds but the reply can't be used (cut off, refused...)."""


GENERATION_PROMPT = """\
Given ONLY the vocabulary listed here, generate a {min_len}-{max_len} character \
Simplified Mandarin text as a pinyin decoding exercise for an English-speaking \
Mandarin student. Each word is listed with its pinyin reading and, where given, its \
part of speech; use each word ONLY in that reading and sense. The second list contains \
"frontier" words that MUST be MOSTLY included in the passage (at LEAST {frontier_min}), \
while the first list contains words the user already knows - these can be used WHENEVER \
appropriate. Do NOT under ANY CIRCUMSTANCES use any vocabulary, reading or sense that is \
not in one of these two lists, at ANY POINT in the passage. This passage should be \
formatted with NO SPACES. Reply with ONLY the passage.

LIST 1 - known words:
{known}

LIST 2 - frontier words:
{frontier}"""


def format_words(words: list[ClaudeVocabTriple]) -> str:
    """One word per line: chars, pinyin, and part of speech when there is one."""
    return "\n".join(
        " ".join(part for part in (w.chars, w.pinyin, w.sense) if part) for w in words
    )


def build_generation_prompt(
    known: list[ClaudeVocabTriple],
    frontier: list[ClaudeVocabTriple],
    passage_len: tuple[int, int],
    frontier_min: int,
) -> str:
    return GENERATION_PROMPT.format(
        min_len=passage_len[0],
        max_len=passage_len[1],
        frontier_min=frontier_min,
        known=format_words(known),
        frontier=format_words(frontier),
    )


def count_tokens(client: anthropic.Anthropic, prompt: str) -> int:
    """Prompt size in tokens. Free: generates nothing."""
    return client.messages.count_tokens(
        model=MODEL, messages=[{"role": "user", "content": prompt}]
    ).input_tokens


def generate(client: anthropic.Anthropic, prompt: str) -> anthropic.types.Message:
    """One generation request. Callers should check stop_reason before using the text."""
    return client.messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        output_config={"effort": EFFORT},
        messages=[{"role": "user", "content": prompt}],
    )


def response_text(message: anthropic.types.Message) -> str:
    return "".join(b.text for b in message.content if b.type == "text").strip()


# ------------------------------
# Reading Resolution (PRD §VIII.C step 5)
# ------------------------------
RESOLUTION_PROMPT = """\
Some words in this Mandarin passage have more than one possible reading. For each \
question, choose the option that matches how the marked word 【】 is used in context. \
Reply with the option numbers only, in question order.

PASSAGE:
{passage}

QUESTIONS:
{questions}"""

RESOLUTION_SCHEMA = {
    "type": "object",
    "properties": {"choices": {"type": "array", "items": {"type": "integer"}}},
    "required": ["choices"],
    "additionalProperties": False,
}

CONTEXT_UNITS = 6  # units shown on each side of the marked word


def build_resolution_prompt(units: list[str], ambiguous: list[AmbiguousUnit]) -> str:
    """Blind by design: never mentions which readings the user knows (PRD §VIII.C)."""
    questions = []
    for number, unit in enumerate(ambiguous, start=1):
        before = "".join(units[max(0, unit.position - CONTEXT_UNITS) : unit.position])
        after = "".join(units[unit.position + 1 : unit.position + 1 + CONTEXT_UNITS])
        options = " ".join(
            f"({i}) {' '.join(part for part in (o.pinyin, o.sense) if part)}"
            for i, o in enumerate(unit.options, start=1)
        )
        questions.append(
            f"{number}. {before}【{units[unit.position]}】{after}\n   {options}"
        )
    return RESOLUTION_PROMPT.format(
        passage="".join(units), questions="\n".join(questions)
    )


def resolve_readings(
    client: anthropic.Anthropic, units: list[str], ambiguous: list[AmbiguousUnit]
) -> list[int]:
    """Asks which reading each ambiguous unit has. Returns 1-based option numbers."""
    message = client.messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        output_config={
            "effort": RESOLUTION_EFFORT,
            "format": {"type": "json_schema", "schema": RESOLUTION_SCHEMA},
        },
        messages=[
            {"role": "user", "content": build_resolution_prompt(units, ambiguous)}
        ],
    )
    return json.loads(usable_text(message))["choices"]


def generate_passage(client: anthropic.Anthropic, prompt: str) -> str:
    return usable_text(generate(client, prompt))


def usable_text(message: anthropic.types.Message) -> str:
    logger.info(
        "Claude usage: %d input, %d output tokens",
        message.usage.input_tokens,
        message.usage.output_tokens,
    )
    text = response_text(message)
    if message.stop_reason != "end_turn" or not text:
        raise NoUsableReplyError(f"stop_reason={message.stop_reason}")
    return text
