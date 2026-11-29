"""Interview-prep endpoint — the gap, turned into questions by Gemini."""

from fastapi import APIRouter, HTTPException, status

from ..schemas import InterviewPrepRequest, InterviewPrepResponse, InterviewQuestion
from ..services.gemini import (
    GeminiError,
    GeminiNotConfiguredError,
    generate_interview_questions,
)
from ..services.matcher import compare_skills
from ..services.normalizer import normalize_skills

router = APIRouter(tags=["interview"])


@router.post(
    "/interview-prep",
    response_model=InterviewPrepResponse,
    summary="Generate interview questions for the candidate's skill gaps",
)
def interview_prep(payload: InterviewPrepRequest) -> InterviewPrepResponse:
    """Turn the gap from `/match` into questions a real interviewer would ask.

    The gap is recomputed here instead of being passed in, so `/match` and
    `/interview-prep` can never disagree about what the candidate is missing.
    When the CV already covers the job description, the whole requirement list
    becomes the focus and the questions probe the claimed skills instead.

    Requires `GOOGLE_API_KEY`. Without it the endpoint fails with **503**, not
    a 500 — a missing key is a deployment problem, not a bug in the request.
    """
    jd_skills = normalize_skills(payload.jd_skills)
    if not jd_skills:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="jd_skills must contain at least one skill name",
        )

    cv_skills = normalize_skills(payload.cv_skills)
    result = compare_skills(cv_skills, jd_skills)
    focus_skills = result.missing or jd_skills

    try:
        generated = generate_interview_questions(
            cv_skills=cv_skills,
            jd_skills=jd_skills,
            missing_skills=result.missing,
            num_questions=payload.num_questions,
        )
    except GeminiNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except GeminiError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Gemini failed to generate questions: {exc}",
        ) from exc

    return InterviewPrepResponse(
        questions=[
            InterviewQuestion(
                skill=question.skill,
                question=question.question,
                difficulty=question.difficulty,
                why=question.why,
            )
            for question in generated.questions
        ],
        missing_skills=result.missing,
        focus_skills=focus_skills,
        model=generated.model,
        latency_ms=generated.latency_ms,
    )
