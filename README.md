# Moxie

[![CI](https://github.com/bytzhao/moxie/actions/workflows/ci.yml/badge.svg)](https://github.com/bytzhao/moxie/actions/workflows/ci.yml)
![Python 3.14](https://img.shields.io/badge/python-3.14-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**A typing game-inspired Chinese reading trainer that generates personalized and difficulty-calibrated practice passages, then grades you on every character.**

Learners who speak Mandarin well often can't *read* it at the same level. The bottleneck is decoding, or looking at a character and producing its sound, which Moxie targets directly. It tracks which of the ~11,000 words in the official HSK 3.0 vocabulary you know, has Claude write a short passage built almost entirely from those words plus a handful of "frontier" words you most need to practice, and asks you to type the pinyin (romanized pronunciation, with tone numbers) for every character. Your answer is graded character by character and fed back into your vocabulary profile, which shapes the next passage.

> **Status:** Phase 1 proof of concept. The first usable version is live: it runs in the background on my Mac, and I'm using it for two weeks (December 30th, 2026 to January 13th, 2027) before adding features. Phone access is optional and not set up yet. See [Roadmap](#roadmap).

---

## How it works

Every passage both tests the learner and updates the model of what they know.

```mermaid
flowchart LR
    A["Vocabulary profile<br/>(per-word status tiers)"] --> B["Passage generation<br/>(Claude, constrained vocab)"]
    B --> C["Segmentation & validation<br/>(BiMM + checks)"]
    C -- "invalid: one fresh retry" --> B
    C --> D["Learner types pinyin"]
    D --> E["Grading<br/>(tone check + weighted edit distance)"]
    E --> F["State update<br/>(promotion / demotion rules)"]
    F --> A
```

Inside the app, Claude is used only for passage generation. Everything that decides what counts as correct, including segmentation, validation, grading, and vocabulary state changes, is deterministic code. The one exception is asking the model which reading of an ambiguous word a passage uses. The model's output is not trusted until it passes validation.

## Engineering highlights

**Validating LLM output instead of trusting it.** A passage is checked against the learner's known vocabulary before it is shown. Characters outside the HSK list (hallucinations), words or readings the learner hasn't encountered, and too few frontier words all reject it. A rejected passage is replaced by one fresh attempt, then the request fails. The design was simplified after a [20-passage experiment](docs/ROADMAP.md) showed that real failures were ordinary phrases being segmented too strictly.

**Word segmentation without spaces.** Written Chinese has no word boundaries, and a vocabulary list alone can't resolve overlapping matches (中国人民 can be 中国 + 人民 or 中国人 + 民). Moxie uses a hand-written bidirectional maximum-matching (BiMM) segmenter over the HSK dictionary rather than an off-the-shelf library, so that segmentation and validation share one source of truth.

**Characters with more than one pronunciation.** Most ambiguous characters are settled once they're segmented into a compound with a single reading. For the rest (e.g. 得, 长), Moxie looks up every HSK reading of the word and asks the model, in a separate request that doesn't reveal what the learner knows, which one the passage uses.

**Grading that tells a slip from a gap.** Tone errors are always severe. Beyond that, the grader distinguishes systematic phonological slips from real knowledge gaps:
- *Exact-match variants:* retroflex blur (zh/z, ch/c, sh/s), nasal confusion (n/ng) and ü typed as u are each generated as a candidate string and matched by equality. Either v or ü is accepted for ü.
- *Typos:* for syllables of four or more letters, a Levenshtein distance whose substitution cost is weighted by physical distance on a QWERTY keyboard. A normalized distance under a fixed threshold counts as a typo, not an error.

**An explicit learner state machine.** Each word sits in one of five tiers (Not Encountered → Learning → Familiar → Solid → Mastered). Promotion requires a streak of consecutive correct answers (3 / 3 / 5). Demotion floors soften as tier rises, since well-practiced words recover faster. Errors on a compound word propagate down to the specific character that was missed, but promotions don't propagate, because recognizing a character in one word isn't evidence of recognizing it elsewhere.

**Logging for future modeling.** Every graded word is written to an append-only appearance log. Encounter density is derived from that log instead of being stored per word, which would mean rewriting ~11k rows every session. The log also accumulates the review history a fitted scheduler (e.g. half-life regression) will need in a later phase. The current scheduling constants are hand-set and named so they can be replaced.

## Design documentation

Moxie is specified before it is built. The [Product Requirements Document](docs/PRD_0.3.md) covers the data model, the generation and grading specifications, and the state-machine rules. Its **Decision Log** (§XIX) records each major design choice together with the evidence that would justify revisiting it.

## Stack

| Layer | Choice |
|---|---|
| Backend | Python 3.14, FastAPI |
| Database | SQLite via SQLAlchemy 2.0 ORM |
| LLM | Claude Sonnet, passage generation only |
| Frontend | Vanilla HTML / CSS / JavaScript (no framework) |
| Tooling | pytest, ruff, GitHub Actions |

## Repository layout

```
backend/
  main.py          serves the web pages and the API: GET /api/health, POST /api/fpg, POST /api/grade
  grading.py       grading orchestrator: input checks → levenshtein → csm → appearance log
  levenshtein.py   per-character grading: tone check, variant matching, weighted edit distance
  csm.py           learner state machine: promotions, demotions, compound→character demotions
  generation.py    generation orchestrator; word selection and recency scoring
  segmenter.py     BiMM segmentation and word-level passage validation
  resolution.py    maps segmented words to vocabulary IDs and checks them
  llm.py           Claude API calls and prompt templates
  models.py        SQLAlchemy ORM models
  schemas.py       shared dataclasses and enums
data/
  hsk30.txt        HSK 3.0 vocabulary (static, generated by prepare_hsk30.py)
  hsk_vocab.py     loads hsk30.txt into memory
  db.py, seed.py   database connection and one-time seeding / baseline calibration
experiments/       one-off scripts, starting with the 20-passage generation trial
docs/              PRD, roadmap, earlier concept docs
tests/             pytest suites for segmentation, word selection, recency scoring, grading and state changes
frontend/          generate, decode, and results pages, plus shared style.css and app.js
```

## Running locally

Requires Python 3.14.

```bash
git clone https://github.com/bytzhao/moxie.git
cd moxie
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env        # then fill in the values
python -m data.seed         # creates data/moxie.db and calibrates the vocabulary profile

pytest                      # run the test suite
ruff check . && ruff format --check .
```

`python -m data.seed` only fills an empty database. On one that is already seeded it stops and changes nothing. If you delete the database and re-seed, restart the server, since it caches vocabulary IDs in memory.

Start a development server and open <http://127.0.0.1:8001>:

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
uvicorn backend.main:moxie --reload --port 8001
```

Each generated passage calls the Claude API and costs a few cents.

To work on the pages without generating anything, run the UI preview instead and open <http://127.0.0.1:8002/preview>. It serves the same `frontend/` files with sample passages and results, and uses neither Claude nor a database:

```bash
uvicorn dev.preview:preview --reload --port 8002
```

To run it in the background on a Mac and reach it from a phone, see [docs/DEPLOY.md](docs/DEPLOY.md).

## Roadmap

- [x] HSK 3.0 dataset preparation and database seeding
- [x] Grading engine and learner state machine
- [x] API routes wiring grading end to end
- [x] Word selection, recency scoring and segmentation
- [x] 20-passage experiment and Claude passage generation
- [x] Plain generate / decode / results pages
- [x] Fixes before real use
- [x] Deployment for personal use
- [ ] **Now:** two weeks of real use (December 30th, 2026 to January 13th, 2027)

No new features until those two weeks are over. A live typing cursor and other extras are deferred.

Detailed task breakdown: [docs/ROADMAP.md](docs/ROADMAP.md).

## AI usage

Moxie started as a learning project in which I wrote nearly all the code myself. In December 2026 the goal changed to getting a working app for personal use, and so did the way it's built.

**Up to commit `7ca8ecd` (November 9th, 2026):** I wrote the segmentation, grading, state machine, schema, recency scoring and their tests by hand, including tracing the expected test values through the algorithms myself. Claude Code was limited to design discussion, code review, configuration and boilerplate, some test input data, a polyphonic-character table that has since been removed, and parts of the documentation. Commits where Claude had more than a very small role carry a co-author line. They include the first version of the grading orchestrator (`93f597f`), the part-of-speech handling in `data/seed.py`, and parts of the grading and word-selection tests.

**After that commit:** most of the code and tests are written by Claude Code under my direction and review. I decide product behavior, grading rules and scope, and review at the module level rather than line by line. The working agreement is in [CLAUDE.md](CLAUDE.md).

I wrote most of the [PRD](docs/PRD_0.3.md) up to the same point, with Claude helping on consistency and edits and more heavily on the Decision Log (§XIX). Claude wrote the December 2026 documentation update from my instructions.

## Acknowledgments

- HSK 3.0 vocabulary data adapted from [ivankra/hsk30](https://github.com/ivankra/hsk30) (MIT).

## License

[MIT](LICENSE)
