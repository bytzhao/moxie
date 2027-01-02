# Roadmap

**Goal:** the first usable version. Generate passage → type pinyin → submit → see results → vocab profile updates, deployed for personal use. See PRD §XVI for milestone framing.

**Status (December 30th, 2026):** the first usable version is on `main` and runs in the background on my Mac. The two-week usage period runs from December 30th, 2026 to January 13th, 2027.

## First usable version

### 1. The 20-passage experiment
- [x] minimal generation prompt + Claude call (PRD §VIII.C steps 2–3), enough to run the experiment
- [x] generate about 20 real passages using word lists from `get_elligible_ids()`
- [x] run each through the segmenter; record pass/fail, error type and offending words
- [x] report how often and why passages fail: 7 of 20 failed, all on compounds built entirely from known words (拿走, 穿着, 不难...). No non-HSK words. Raw data in `experiments/results/`.
- [x] decide how much of the retry, ID-resolution and reprompt design (PRD §VIII.C) is needed, and record it in the PRD Decision Log

### 2. Passage generation
- [x] segment with known words first (`segment_passage()`)
- [x] ID resolution and ID-level checks (`resolution.py`), with one blind Claude request for ambiguous readings
- [x] one fresh retry, then an error
- [x] `Passages.passage_text` column; passage and answer key saved
- [x] `POST /api/fpg`, returning `new_word_hints`
- [x] run end to end with real passages (generate → grade) on a copy of the database

### 3. Plain frontend
- [x] `index.html`: length selector and Generate button
- [x] `decode.html`: passage, text input, Submit
- [x] `results.html`: color-coded answer vs. key, promotions and demotions
- [x] live cursor, typing progress and new-word highlights on `decode.html` (added during the usage period)

### 4. Fix before real use
- [x] umlaut: `v` and `ü` are both correct, `u` is a slight error (PRD §X)
- [x] new-word cap: 1/2/3/4 by passage length (PRD §VIII)
- [x] tie-breaking: recency-score ties are broken randomly (PRD §VII)
- [x] compound → character appearances: logged when an already-seen character with matching pinyin is missed (PRD §VII)
- [x] neutral tones: the character's full tone is accepted too (PRD §X)
- [x] 儿 endings: `er0` and `er2` are accepted for `r0` (PRD §X)
- [x] live syllable count while typing
- [x] `grade()` saves everything in one transaction, so a crash partway leaves the passage ungraded and the profile untouched
- [x] `data/seed.py` refuses to run on a database that is already seeded
- [x] word selection reads all words in a few queries instead of one or two per word

### 5. Deploy
- [x] choose a host: my Mac, reachable only from my own devices through Tailscale ([DEPLOY.md](DEPLOY.md))
- [x] `deploy/install.sh`: runs in the background from `~/Moxie`, with a daily database backup
- [ ] optional: set up Tailscale and open Moxie on my phone (I mainly use the MacBook, so deployment counts as finished without it)

Then: **no new features until it has been used for two weeks.** The clock started when deployment finished on December 30th, 2026, and ends January 13th, 2027. Bug fixes are fine. If the app isn't used voluntarily three times in that window, the project stops (PRD §III).

## Done

**Grading and learner state**
- [x] HSK 3.0 dataset, database schema, seeding and baseline calibration
- [x] `sense` column on `hsk_vocab`; sense-only duplicates collapsed at seed
- [x] `levenshtein.py`: tone check, slight-error variants, keyboard-weighted typo distance, tests
- [x] `csm.py`: 3/3/5 promotions, demotion floors, compound → character demotions, tests
- [x] `grading.py`: orchestrator, appearance log, tests
- [x] `main.py`: `GET /api/health`, `POST /api/grade`
- [x] CI: ruff + pytest

**Passage generation groundwork**
- [x] static unit index S1 (`load_hsk_triples_dict()`), replacing `polychars.txt`
- [x] new-word selection: random from the lowest HSK level with unseen words
- [x] recency scoring: time pressure, relative interaction, historical memory, combined score
- [x] frontier / other-encountered split and prompt rows (`get_elligible_ids()`)
- [x] segmenter rewrite: FMM/BMM choice, hallucinated and not-encountered checks, `gen_pinyin` retired
- [x] test suites for all of the above except the S1 builder

## Deferred
Nothing here starts before the two-week usage period ends.

**UI**
- blocking Submit until the length is right (the live syllable count only informs)
- dashboard, usage history, open vocabulary page (`GET /api/vocab`)

**Word selection**
- frequency-based ordering for new words. Candidate sources: jieba `dict.txt`, SUBTLEX-CH; HSK entries missing from the list need a fallback.
- decoding-cost ordering: rank new words by how many unknown characters/readings they add (学生 is nearly free if 学 and 生 are known). Open question: prefer low cost or high cost? Computed at selection time, not stored.

**Cleanup**
- point the segmenter's fallback at S1's keys instead of `HSK_VOCAB`, so the two can't drift (word sets are identical today)
- split selection out of `generation.py` into its own module (PRD §XIV)

**Later phases:** see PRD §XVIII.
