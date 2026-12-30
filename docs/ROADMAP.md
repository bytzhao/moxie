# Roadmap

**Goal:** the first usable version. Generate passage → type pinyin → submit → see results → vocab profile updates, deployed for personal use. See PRD §XVI for milestone framing.

**Status (December 30th, 2026):** grading works end to end through the API. Word selection, recency scoring and the segmenter rewrite are done on `feat/fpg-pipeline`, which is not merged into `main`. No passage has been generated with Claude yet, and the frontend files are empty.

## First usable version

### 1. The 20-passage experiment (next)
- [ ] minimal generation prompt + Claude call (PRD §VIII.C steps 2–3), enough to run the experiment
- [ ] generate about 20 real passages using word lists from `get_elligible_ids()`
- [ ] run each through the segmenter; record pass/fail, error type and offending words
- [ ] report how often and why passages fail
- [ ] decide how much of the retry, ID-resolution and reprompt design (PRD §VIII.C) is needed, and record it in the PRD Decision Log

### 2. Passage generation
Scope of the items marked † depends on the experiment.
- [ ] `backend/llm.py`: Claude call + prompt templates
- [ ] † ID resolution: map each segmented unit to one vocab ID. Some form of this is required, because the answer key is stored as vocab IDs. (`assign_seg_passage_ids()` is an uncommitted stub.)
- [ ] † ID-level checks: ineligible reading, frontier count
- [ ] † retry loop and edit prompts; decide whether resolution calls count toward the retry budget
- [ ] `Passages`: add a passage-text column. `answer_key` holds vocab IDs without punctuation, so the displayed passage can't be rebuilt from it.
- [ ] write the passage to `Passages`; return `new_word_hints`
- [ ] `POST /api/fpg`
- [ ] end-to-end test with a real generated passage

### 3. Plain frontend
- [ ] `index.html`: length selector and Generate button
- [ ] `decode.html`: passage, text input, Submit
- [ ] `results.html`: color-coded answer vs. key, promotions and demotions

### 4. Fix before real use
- [ ] umlaut: accept both `v` and `ü` as correct and grade `u` as a slight error (decided, PRD §X). Today `nv3` and `nu3` for 女 are both graded severe, because the DB stores `ü` and the grader expects `v`.
- [ ] new-word cap: apply the PRD's 1/2/3/4 cap by passage length in `get_new_words()` (approved). Existing tests that expect the uncapped behavior need updating.
- [ ] tie-breaking: break recency-score ties randomly, as the PRD says (approved). The code takes the lowest vocab ID today, and one existing test expects that.
- [ ] compound → character appearances: log them for characters with matching pinyin, as the PRD says (approved)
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
- [x] new-word selection: random from the lowest HSK level with unseen words (per-length cap missing, see section 4)
- [x] recency scoring: time pressure, relative interaction, historical memory, combined score
- [x] frontier / other-encountered split and prompt rows (`get_elligible_ids()`)
- [x] segmenter rewrite: FMM/BMM choice, hallucinated and not-encountered checks, `gen_pinyin` retired
- [x] test suites for all of the above except the S1 builder
- partial: `fpg_orchestrator()` calls selection and the segmenter, but on a hardcoded poem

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
- point the segmenter at S1's keys instead of `HSK_VOCAB`, so the two can't drift (word sets are identical today)
- split selection and resolution out of `generation.py` into their own modules (PRD §XIV)
- segmenter returns errors as data instead of raising them (PRD §VIII.C)

**Later phases:** see PRD §XVIII.
