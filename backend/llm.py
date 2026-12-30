"""
llm.py - Claude transport + prompt templates for passage generation (PRD §VIII.C, §XIV).

Takes plain data in and returns plain data out. Knows nothing about validation rules.
"""

import anthropic

from backend.schemas import ClaudeVocabTriple

MODEL = "claude-sonnet-5-6"
EFFORT = "medium"
MAX_TOKENS = 16000  # includes the model's thinking, not just the passage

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
