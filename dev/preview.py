"""
preview.py - the real web pages with sample data, for working on the UI.

    uvicorn dev.preview:preview --reload --port 8002   ->   http://127.0.0.1:8002/preview

Never calls Claude and never opens a database, so it costs nothing and can't touch the
vocabulary profile. Not part of the installed app: deploy/install.sh doesn't copy dev/.

What's real: the pages in frontend/, syllable splitting, and the per-character grading.
What's fake: the passages (dev/samples.py) and the "Vocabulary changes" list.
"""

import json
from collections.abc import Callable

from fastapi import FastAPI, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from backend.csm import CSMUpdate
from backend.generation import GeneratedPassage
from backend.levenshtein import levenshtein, trim_and_seg
from backend.main import FRONTEND_DIR, GradeRequest, GradeResponse, PassageRequest
from backend.schemas import PinyinError, StatusTier, VocabUnit
from dev.samples import BY_LENGTH, MISTAKES, MISTAKES_ANSWER, Sample

preview = FastAPI()

# position in this list = the fake passage_id
SAMPLES = [*BY_LENGTH.values(), MISTAKES]
ALREADY_GRADED_ID = 409


@preview.middleware("http")
async def no_browser_cache(request, call_next):
    """A plain refresh always shows the latest CSS and JavaScript."""
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


# ------------------------------
# Stand-ins for the Real API
# ------------------------------
@preview.post("/api/fpg")
def fake_passage(passage_req: PassageRequest) -> GeneratedPassage:
    return as_passage(BY_LENGTH[passage_req.passage_length])


@preview.post("/api/grade")
def fake_grade(grade_req: GradeRequest) -> GradeResponse:
    # the same messages as backend/main.py
    if grade_req.passage_id == ALREADY_GRADED_ID:
        raise HTTPException(
            409, f"Passage with ID [{ALREADY_GRADED_ID}] has already been graded."
        )
    if grade_req.passage_id not in range(len(SAMPLES)):
        raise HTTPException(404, f"Passage with ID [{grade_req.passage_id}] not found.")

    sample = SAMPLES[grade_req.passage_id]
    typed, expected = len(trim_and_seg(grade_req.user_passage)), len(sample.answer())
    if typed != expected:
        raise HTTPException(
            400,
            f"You typed {typed} syllables, but the passage has {expected} characters.",
        )
    return grade_sample(sample, grade_req.user_passage)


def as_passage(sample: Sample) -> GeneratedPassage:
    return GeneratedPassage(
        passage_id=SAMPLES.index(sample),
        rendered_text=sample.text,
        char_count=len(sample.answer()),
        new_word_hints=sample.hints(),
        new_char_positions=sample.new_positions(),
    )


def grade_sample(sample: Sample, typed: str, changes: bool = True) -> GradeResponse:
    units = levenshtein(typed, sample.units())
    return GradeResponse(
        user_pinyin=trim_and_seg(typed),
        vocab_error_list=units,
        promo_demo_dict=fake_changes(units) if changes else {},
    )


def fake_changes(units: list[VocabUnit]) -> dict[int, CSMUpdate]:
    """Placeholder, NOT the real rules (backend/csm.py): up to two words up, two down."""
    up = [u for u in units if max(u.error_type) == PinyinError.CORRECT][:2]
    down = [u for u in units if max(u.error_type) >= PinyinError.TONE_ERROR][:2]
    learning, familiar = StatusTier.LEARNING, StatusTier.FAMILIAR
    return {
        unit.vocab_id: CSMUpdate(unit.chars, max(unit.error_type), old, new, 0)
        for group, old, new in ((up, learning, familiar), (down, familiar, learning))
        for unit in group
    }


# ------------------------------
# Scenarios
# ------------------------------
# Each returns the page to open and the sessionStorage contents it reads.
def decode(sample: Sample, draft: str = "", **overrides) -> tuple[str, dict]:
    passage = jsonable_encoder(as_passage(sample)) | overrides
    return "decode.html", {"passage": passage, "draft": draft}


def results(sample: Sample, typed: str, changes: bool = True) -> tuple[str, dict]:
    grade = jsonable_encoder(grade_sample(sample, typed, changes))
    return "results.html", {"result": {"grade": grade, "text": sample.text}}


def every_nth_wrong(sample: Sample, n: int) -> str:
    """The right answer, except that every nth syllable is skipped."""
    answer = sample.answer()
    answer[n - 1 :: n] = ["-"] * len(answer[n - 1 :: n])
    return " ".join(answer)


SHORT, LONG = BY_LENGTH["30-50"], BY_LENGTH["150-250"]
SCENARIOS: dict[str, tuple[str, Callable[[], tuple[str, dict]]]] = {
    "decode-30": ("Typing: 30–50 characters", lambda: decode(SHORT)),
    "decode-50": ("Typing: 50–100", lambda: decode(BY_LENGTH["50-100"])),
    "decode-100": ("Typing: 100–150", lambda: decode(BY_LENGTH["100-150"])),
    "decode-150": ("Typing: 150–250", lambda: decode(LONG)),
    "decode-filled": (
        "Typing: answer already filled in, with every kind of mistake (just press Submit)",
        lambda: decode(MISTAKES, MISTAKES_ANSWER),
    ),
    "decode-too-many": (
        "Typing: too many syllables (red count; Submit shows the length error)",
        lambda: decode(MISTAKES, MISTAKES_ANSWER + " ma0"),
    ),
    "decode-already-graded": (
        "Typing: Submit says the passage was already graded",
        lambda: decode(MISTAKES, MISTAKES_ANSWER, passage_id=ALREADY_GRADED_ID),
    ),
    "results-mistakes": (
        "Results: every kind of mistake",
        lambda: results(MISTAKES, MISTAKES_ANSWER),
    ),
    "results-perfect": (
        "Results: all correct",
        lambda: results(SHORT, " ".join(SHORT.answer())),
    ),
    "results-no-changes": (
        "Results: no vocabulary changes",
        lambda: results(SHORT, every_nth_wrong(SHORT, 10), changes=False),
    ),
    "results-long": (
        "Results: longest passage, many mistakes",
        lambda: results(LONG, every_nth_wrong(LONG, 4)),
    ),
}


@preview.get("/preview", response_class=HTMLResponse)
def scenario_list() -> str:
    links = "".join(
        f'<li><a href="/preview/{name}">{label}</a></li>'
        for name, (label, _) in SCENARIOS.items()
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>UI preview – Moxie</title>
<link rel="stylesheet" href="/style.css">
<main>
  <h1>UI preview</h1>
  <p class="muted">Sample data only: no Claude calls, nothing saved.</p>
  <ul>{links}<li><a href="/">Landing page (Generate returns a sample)</a></li></ul>
</main>
</html>"""


@preview.get("/preview/{name}", response_class=HTMLResponse)
def open_scenario(name: str) -> str:
    """Fills sessionStorage the way the previous page would have, then opens the page."""
    if name not in SCENARIOS:
        raise HTTPException(404, "No such preview. See /preview for the list.")
    page, stored = SCENARIOS[name][1]()
    return f"""<!DOCTYPE html>
<meta charset="utf-8">
<script>
  sessionStorage.clear();
  for (const [key, value] of Object.entries({json.dumps(stored)}))
    sessionStorage.setItem(key, JSON.stringify(value));
  location.replace("/{page}");
</script>"""


preview.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
