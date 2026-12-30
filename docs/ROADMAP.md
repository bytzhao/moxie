# Roadmap

**Goal:** the first usable version. Generate passage → type pinyin → submit → see results → vocab profile updates, deployed for personal use. See PRD §XVI for milestone framing.

**Status (December 30th, 2026):** generating and grading passages both work through the API. The frontend files are empty. Nothing since `main` has been merged.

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

### 3. Plain frontend (next)
- [ ] `index.html`: length selector and Generate button
- [ ] `decode.html`: passage, text input, Submit
- [ ] `results.html`: color-coded answer vs. key, promotions and demotions

### 4. Fix before real use
- [x] umlaut: `v` and `ü` are both correct, `u` is a slight error (PRD §X)
- [x] new-word cap: 1/2/3/4 by passage length (PRD §VIII)
- [x] tie-breaking: recency-score ties are broken randomly (PRD §VII)
- [x] compound → character appearances: logged when an already-seen character with matching pinyin is missed (PRD §VII)
- [ ] neutral-tone entries: the HSK data has 还是 as `hai2 shi0` and 主意 as `zhu3 yi0`, so typing the full tone is graded severe. Decide whether to accept both.
- [ ] `grade()` commits in several separate sessions, so a crash partway leaves a half-applied grade
- [ ] `data/seed.py` is not safe to re-run: it duplicates the whole `hsk_vocab` table
- [ ] per-word queries in `compute_recency_scores()` and `seed_claude_triples()`

### 5. Deploy
- [ ] choose a host, how access is restricted, and where the SQLite file lives and is backed up
- [ ] deploy

Then: **no new features until it has been used for two weeks.** The clock starts once deployment is finished. If the app isn't used voluntarily three times in that window, the project stops (PRD §III).

## Done

**Grading and learner state (on `main`)**
- [x] HSK 3.0 dataset, database schema, seeding and baseline calibration
- [x] `sense` column on `hsk_vocab`; sense-only duplicates collapsed at seed
- [x] `levenshtein.py`: tone check, slight-error variants, keyboard-weighted typo distance, tests
- [x] `csm.py`: 3/3/5 promotions, demotion floors, compound → character demotions, tests
- [x] `grading.py`: orchestrator, appearance log, tests
- [x] `main.py`: `GET /api/health`, `POST /api/grade`
- [x] CI: ruff + pytest

**Passage generation groundwork (on `feat/fpg-pipeline`, not merged)**
- [x] static unit index S1 (`load_hsk_triples_dict()`), replacing `polychars.txt`
- [x] new-word selection: random from the lowest HSK level with unseen words
- [x] recency scoring: time pressure, relative interaction, historical memory, combined score
- [x] frontier / other-encountered split and prompt rows (`get_elligible_ids()`)
- [x] segmenter rewrite: FMM/BMM choice, hallucinated and not-encountered checks, `gen_pinyin` retired
- [x] test suites for all of the above except the S1 builder

## Deferred
Nothing here starts before the two-week usage period ends.

**UI**
- live caret and keystroke color-coding (PRD Decision Log §2)
- frontend length check before submitting
- dashboard, usage history, open vocabulary page (`GET /api/vocab`)

**Word selection**
- frequency-based ordering for new words. Candidate sources: jieba `dict.txt`, SUBTLEX-CH; HSK entries missing from the list need a fallback.
- decoding-cost ordering: rank new words by how many unknown characters/readings they add (学生 is nearly free if 学 and 生 are known). Open question: prefer low cost or high cost? Computed at selection time, not stored.

**Cleanup**
- point the segmenter's fallback at S1's keys instead of `HSK_VOCAB`, so the two can't drift (word sets are identical today)
- split selection out of `generation.py` into its own module (PRD §XIV)

**Later phases:** see PRD §XVIII.
