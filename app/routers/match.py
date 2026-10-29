"""Skill gap analysis endpoint."""

from fastapi import APIRouter, HTTPException, status

from ..schemas import MatchRequest, MatchResponse, ScoreBreakdown
from ..services.matcher import OVERLAP_WEIGHT, TFIDF_WEIGHT, compare_skills
from ..services.normalizer import normalize_skills

router = APIRouter(tags=["match"])

_FORMULA = f"{TFIDF_WEIGHT:g} * tfidf_cosine + {OVERLAP_WEIGHT:g} * overlap_ratio"


@router.post(
    "/match",
    response_model=MatchResponse,
    summary="Compare CV skills against job-description skills",
)
def match_skills(payload: MatchRequest) -> MatchResponse:
    """Gap analysis between a CV and a job description.

    Takes skill lists, not raw text — the caller gets those from
    `/extract-skills`. That keeps this endpoint free of the 513 MB model: it
    answers in microseconds and still works while the checkpoint is missing.

    `score` is the hybrid `0.6 * TF-IDF cosine + 0.4 * JD overlap`; both halves
    are returned in `score_breakdown` so the number is explainable rather than
    magic.
    """
    jd_skills = normalize_skills(payload.jd_skills)
    if not jd_skills:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="jd_skills must contain at least one skill name",
        )

    result = compare_skills(payload.cv_skills, payload.jd_skills)

    return MatchResponse(
        matched=result.matched,
        missing=result.missing,
        extra=result.extra,
        score=result.score,
        score_breakdown=ScoreBreakdown(
            tfidf_cosine=result.tfidf_cosine,
            overlap_ratio=result.overlap_ratio,
            tfidf_weight=TFIDF_WEIGHT,
            overlap_weight=OVERLAP_WEIGHT,
            formula=_FORMULA,
        ),
        matched_count=result.matched_count,
        missing_count=result.missing_count,
        extra_count=result.extra_count,
    )
