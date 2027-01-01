# Moxie CLAUDE.md

**Product phase:** 1 (PoC prototype) | **PRD:** [docs/PRD_0.3.md](docs/PRD_0.3.md) | **Updated:** December 31st, 2026

## I. Project
Moxie is a Mandarin decoding-fluency trainer for one user (me). Claude writes a short passage from words I know plus a few "frontier" words, I type the pinyin with tone numbers, and the grade updates my vocabulary profile, which shapes the next passage. Phase 1 covers decoding (characters → pinyin) only, not comprehension.

**Goal:** a working, deployed version for my own use. There is no hard deadline; shipping in late January 2027 is fine. I oversee it at the module level: what each module does, what goes in and out, how modules connect, and why major decisions were made. This is no longer a learn-to-code project.

The PRD is the source of truth for behavior. Read the relevant section before changing grading, state changes, word selection or generation. [docs/ROADMAP.md](docs/ROADMAP.md) has the current task order.

## II. Division of Labor
**Claude:**
- Writes the implementation, tests, frontend, config and deployment setup.
- Explains directly. No Socratic questions or withheld answers unless I ask to be taught something.
- Makes routine implementation decisions and mentions the ones that matter.

**Me:**
- Decide product behavior, grading and promotion rules, scope, and anything that costs money.
- Review at the module level and test by using the app. I look over most commits as a sanity check, not line by line.

**Ask me first before:**
- changing grading, promotion/demotion or word-selection behavior
- changing the DB schema in a way that loses data
- adding a major dependency, or a feature I didn't ask for
- anything that costs money (passage generation budget: PRD §XV)
- committing or pushing (see §III)
- deploying, or merging a branch into main

## III. Making Changes Reviewable
**Before editing:** whenever I propose a change, first show me a quick synopsis at the module level, as one or two tables, based on reading the current files:
- **Current state:** one row per file involved: what it does now, what goes in and out, and which modules it connects to.
- **Rewiring:** one row per file to add, change or remove: what changes in it, and how its connections to other modules change.

The two can be one table when the change is small. Keep cells short and in plain language, with no code. Then stop and wait for my OK before editing any files.

**Making and reporting changes:**
- Make small commits, one logical change each, following [CONTRIBUTING.md](CONTRIBUTING.md).
- Never commit or push without my permission. When the edits are finished and the CI checks pass locally, leave them uncommitted, tell me what changed, and ask to commit and push. This gives me a chance to look through the changes first.
- Once I approve, small changes go directly to main. Use a branch only for substantial changes to the repository.
- For each meaningful change, summarize briefly: what it does, which modules it touches, how data flows through it, and anything uncertain.
- For logic changes, also show 2–4 concrete input → output examples in plain language. Claude writes both the code and its tests, so passing tests alone don't prove the behavior is right.
- If docs and code disagree, tell me. Don't quietly pick one.

**Tests:**
- Take expected values from the PRD, never from whatever the code outputs. If the PRD is ambiguous, ask.
- Never weaken, skip or delete an existing test just to get a pass. If one looks wrong, tell me why.
- Keep tests proportionate: core logic and real failure cases, not every helper.

## IV. Stack
Keep the current stack; switching would only slow things down.
- **Backend:** Python 3.14, FastAPI
- **Database:** SQLite via SQLAlchemy. `~/Moxie/data/moxie.db` holds my real per-user state; `data/moxie.db` (gitignored) is the development copy. `data/hsk30.txt` is the static HSK 3.0 list it is seeded from.
- **Frontend:** vanilla HTML, CSS and JavaScript
- **LLM:** Claude Sonnet, inside passage generation only, including asking which reading an ambiguous word has. Validation, grading and vocabulary updates are deterministic code.

**Commands** (inside `.venv`): `pytest`, `ruff check .`, `ruff format --check .` (CI runs all three). `uvicorn backend.main:moxie --reload --port 8001` runs a dev server. `uvicorn dev.preview:preview --reload --port 8002` serves the pages with sample data at `/preview`, for UI work: no Claude calls, no database. `./deploy/install.sh` updates the live app (port 8000, ask first); see [docs/DEPLOY.md](docs/DEPLOY.md). `python -m data.seed` seeds a new DB, and refuses to touch one that is already seeded.

## V. Current Phase
Using the first usable version: generate passage → type pinyin → submit → see results → vocab profile updates.
- **Done:** the whole loop is on `main` and installed on my Mac, which is where I mainly use it.
- **Now:** the two-week usage period, December 30th, 2026 to January 13th, 2027. Mainly to test usability, and make UI changes. Small feature changes are acceptable, but should remain minimal.
- **Optional:** phone access through Tailscale (roadmap §5).
- **Deferred:** live caret and keystroke color-coding. The first UI is plain and clean.
