"""
passage_trial.py - the 20-passage experiment (docs/ROADMAP.md, section 1).

Generates real passages with Claude, runs each through the segmenter once (no retries),
and records how often and why they fail. Only reads the database.

    python -m experiments.passage_trial               # prompt sizes only, free
    python -m experiments.passage_trial --run         # generate passages, costs money
"""

import argparse
import json
import re
from datetime import datetime
from pathlib import Path

import anthropic

from backend import llm
from backend.generation import (
    FRONTIER_ALLOWANCE,
    NEW_WORDS_MAX,
    get_elligible_ids,
    load_hsk_triples_dict,
)
from backend.segmenter import HallucinatedWordsError, NotEncounteredWordsError, bimm
from data.db import SessionLocal

USER_ID = 1
RESULTS_DIR = Path(__file__).parent / "results"

# claude-sonnet-5-6, USD per token
INPUT_PRICE = 2 / 1_000_000
OUTPUT_PRICE = 10 / 1_000_000


def evaluate(passage: str, frontier: dict, known: dict, hsk_index) -> dict:
    """Runs one passage through the segmenter and describes the outcome."""
    result = {"han_chars": len(re.findall(r"[\u3007\u4e00-\u9fff]", passage))}
    try:
        units = bimm(passage, frontier, known, hsk_index)
    except HallucinatedWordsError as e:
        return result | {"outcome": "hallucinated", "words": e.halluc_words_list}
    except NotEncounteredWordsError as e:
        return result | {"outcome": "not_encountered", "words": e.unlearned_words_list}

    words = [u for u in units if u in hsk_index]
    # string-level only: a frontier word counts whichever reading was used
    frontier_used = {
        t.vocab_id for u in words for t in hsk_index[u] if t.vocab_id in frontier
    }
    ambiguous = [u for u in words if len({t.pinyin for t in hsk_index[u]}) > 1]
    return result | {
        "outcome": "passed",
        "units": units,
        "frontier_used": len(frontier_used),
        "ambiguous_pinyin": ambiguous,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="store_true", help="generate (costs money)")
    parser.add_argument("--per-length", type=int, default=5)
    parser.add_argument(
        "--max-cost", type=float, default=3.0, help="stop past this USD"
    )
    args = parser.parse_args()

    client = anthropic.Anthropic()
    hsk_index = load_hsk_triples_dict(SessionLocal)
    results, spent = [], 0.0
    out_path = RESULTS_DIR / f"{datetime.now():%Y%m%d-%H%M%S}.json"

    for passage_len, (frontier_min, frontier_max) in FRONTIER_ALLOWANCE.items():
        for _ in range(args.per_length if args.run else 1):
            _, frontier, known = get_elligible_ids(
                USER_ID,
                datetime.now(),
                frontier_max,
                NEW_WORDS_MAX[passage_len],
                SessionLocal,
            )
            prompt = llm.build_generation_prompt(
                [known[i] for i in sorted(known)],
                [frontier[i] for i in sorted(frontier)],
                passage_len,
                frontier_min,
            )
            if not args.run:
                tokens = llm.count_tokens(client, prompt)
                print(
                    passage_len, f"{tokens} tokens, input ${tokens * INPUT_PRICE:.4f}"
                )
                continue

            if spent >= args.max_cost:
                print(f"Stopped: spent ${spent:.2f}, limit ${args.max_cost:.2f}")
                return

            message = llm.generate(client, prompt)
            passage = llm.response_text(message)
            cost = (
                message.usage.input_tokens * INPUT_PRICE
                + message.usage.output_tokens * OUTPUT_PRICE
            )
            spent += cost
            if message.stop_reason == "end_turn" and passage:
                outcome = evaluate(passage, frontier, known, hsk_index)
            else:
                outcome = {"outcome": f"no_passage ({message.stop_reason})"}

            results.append(
                {
                    "length": passage_len,
                    "frontier_min": frontier_min,
                    "frontier": [w.chars for w in frontier.values()],
                    "passage": passage,
                    "output_tokens": message.usage.output_tokens,
                    "cost": cost,
                }
                | outcome
            )
            # saved after every passage, so a crash loses nothing already paid for
            RESULTS_DIR.mkdir(exist_ok=True)
            out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2))
            print(
                passage_len,
                outcome["outcome"],
                outcome.get("words", ""),
                f"${cost:.3f}",
            )

    if args.run:
        passed = sum(r["outcome"] == "passed" for r in results)
        print(
            f"{passed}/{len(results)} passed, ${spent:.2f} total, saved to {out_path}"
        )


if __name__ == "__main__":
    main()
