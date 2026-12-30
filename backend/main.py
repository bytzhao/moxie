"""
Main FastAPI app that defines the HTTP routes and which files are responsible for which.
- receives JS fetch() calls from html files, which are translated to HTTP requests.
- immediately computes timestamp once user response has been received
"""

import logging
from datetime import datetime
from pathlib import Path
from typing import Literal

import anthropic
from fastapi import FastAPI, HTTPException, status
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.csm import CSMUpdate
from backend.generation import (
    GeneratedPassage,
    PassageGenerationError,
    fpg_orchestrator,
)
from backend.grading import (
    PassageAlreadyGradedError,
    PassageNotFoundError,
    PassageUserIDMismatchError,
    UserPassageLenError,
    grade,
)
from backend.levenshtein import trim_and_seg
from backend.schemas import VocabUnit

logger = logging.getLogger(__name__)

# instantiates ASGI app that handles uvicorn requests to routing table -> backend funcs
moxie = FastAPI()

# TODO: replace with auth
USER_ID = 1


PASSAGE_LENGTHS = {
    "30-50": (30, 50),
    "50-100": (50, 100),
    "100-150": (100, 150),
    "150-250": (150, 250),
}


class PassageRequest(BaseModel):
    passage_length: Literal["30-50", "50-100", "100-150", "150-250"]


# Pydantic model contracts for grading pipeline I/O
class GradeRequest(BaseModel):
    passage_id: int
    user_passage: str


class GradeResponse(BaseModel):
    user_pinyin: list[str]  # the submission split per character, aligned with the key
    vocab_error_list: list[VocabUnit]
    promo_demo_dict: dict[int, CSMUpdate]


@moxie.get("/api/health")
async def get_health():
    return {"status": "OK"}


@moxie.post("/api/fpg")
def generate_user_passage(passage_req: PassageRequest) -> GeneratedPassage:
    try:
        return fpg_orchestrator(PASSAGE_LENGTHS[passage_req.passage_length], USER_ID)
    except PassageGenerationError as err:
        # 502 bad gateway: Claude answered, but no attempt was usable
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Couldn't generate a valid passage. Please try again.",
        ) from err
    except anthropic.AnthropicError as err:
        # 503 service unavailable: rejected key, no credit, rate limit, network...
        logger.exception("Claude request failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Couldn't reach Claude. See the server log for details.",
        ) from err


@moxie.post("/api/grade")
def grade_user(grade_req: GradeRequest) -> GradeResponse:
    # compute timestamp
    time_submitted_at = datetime.now()

    try:
        errors, promos_demos = grade(
            passage_id=grade_req.passage_id,
            user_passage=grade_req.user_passage,
            user_id=USER_ID,
            timestamp=time_submitted_at,
        )
    except PassageNotFoundError as err:
        # 404 not found
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Passage with ID [{err.passage_id}] not found.",
        ) from err
    except PassageUserIDMismatchError as err:
        # 403 forbidden
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"User [{USER_ID}] doesn't match user passage {err.passage_id} was generated for.",
        ) from err
    except PassageAlreadyGradedError as err:
        # 409 conflict
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Passage with ID [{err.passage_id}] has already been graded.",
        ) from err

    except UserPassageLenError as err:
        # 400 bad request
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"You typed {len(err.seg_user_passage)} syllables, but the passage has {err.correct_len} characters.",
        ) from err

    # otherwise, send back to frontend
    user_grade = GradeResponse(
        user_pinyin=trim_and_seg(grade_req.user_passage),
        vocab_error_list=errors,
        promo_demo_dict=promos_demos,
    )
    return user_grade


# the web pages; mounted last so it never shadows the API routes above
FRONTEND_DIR = Path(__file__).parent.parent / "frontend"
moxie.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
