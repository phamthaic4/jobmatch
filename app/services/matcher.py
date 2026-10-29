"""Skill gap analysis and the hybrid match score.

Everything here is a pure function over plain lists: no FastAPI, no model, no
network. That keeps the scorer testable without the 513 MB checkpoint, and
Week 11's recruiter mode (``/rank``) only has to call :func:`hybrid_score` once
per candidate.

The score is the baseline comparison used in the project write-up::

    score = 0.6 * tfidf_cosine + 0.4 * jd_overlap

The two halves fail in opposite directions, which is why both are needed.
``jd_overlap`` is pure recall of the job's requirements and ignores how much
unrelated noise the CV carries; ``tfidf_cosine`` punishes that noise, because
every extra skill inflates the CV vector's norm. A CV that matches the whole
stack plus twenty unrelated tools keeps ``overlap == 1.0`` but loses cosine —
exactly the behaviour a recruiter wants from a ranking.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .normalizer import normalize_skills

TFIDF_WEIGHT = 0.6
OVERLAP_WEIGHT = 0.4

# One skill is one token. Skills contain spaces ("machine learning") and
# punctuation ("c/c++", ".net", "ci/cd"), so the default word tokenizer would
# shred them. A separator that never appears inside a skill keeps them atomic.
_SKILL_SEPARATOR = " | "


@dataclass(frozen=True)
class MatchResult:
    """Outcome of comparing a CV's skills against a job description's."""

    matched: list[str]
    missing: list[str]
    extra: list[str]
    score: float
    tfidf_cosine: float
    overlap_ratio: float

    @property
    def matched_count(self) -> int:
        return len(self.matched)

    @property
    def missing_count(self) -> int:
        return len(self.missing)

    @property
    def extra_count(self) -> int:
        return len(self.extra)


def _atomic_skills(document: str) -> list[str]:
    """Tokenizer for the TF-IDF vectoriser: one document = one skill list."""
    return [token for token in document.split(_SKILL_SEPARATOR) if token]


def _tfidf_cosine(cv_skills: list[str], jd_skills: list[str]) -> float:
    """Cosine similarity between the CV and JD skill sets in TF-IDF space."""
    if not cv_skills or not jd_skills:
        return 0.0

    vectorizer = TfidfVectorizer(analyzer=_atomic_skills, norm="l2")
    matrix = vectorizer.fit_transform(
        [_SKILL_SEPARATOR.join(cv_skills), _SKILL_SEPARATOR.join(jd_skills)]
    )
    similarity = cosine_similarity(matrix[0:1], matrix[1:2])[0][0]
    return float(similarity)


def compare_skills(cv_skills: Iterable[str], jd_skills: Iterable[str]) -> MatchResult:
    """Compare two skill lists and score the fit.

    Inputs are normalised first, so ``K8s`` in a CV really does satisfy
    ``kubernetes`` in the job description. Order is preserved — ``missing``
    follows the job description's order because that is the order a candidate
    reads the advert in.
    """
    cv = normalize_skills(cv_skills)
    jd = normalize_skills(jd_skills)

    cv_set = set(cv)
    jd_set = set(jd)

    matched = [skill for skill in jd if skill in cv_set]
    missing = [skill for skill in jd if skill not in cv_set]
    extra = [skill for skill in cv if skill not in jd_set]

    cosine = _tfidf_cosine(cv, jd)
    overlap = len(matched) / len(jd) if jd else 0.0
    score = TFIDF_WEIGHT * cosine + OVERLAP_WEIGHT * overlap

    return MatchResult(
        matched=matched,
        missing=missing,
        extra=extra,
        score=round(score, 4),
        tfidf_cosine=round(cosine, 4),
        overlap_ratio=round(overlap, 4),
    )


def hybrid_score(cv_skills: Iterable[str], jd_skills: Iterable[str]) -> float:
    """Just the 0–1 score — what ``/rank`` sorts on in Week 11."""
    return compare_skills(cv_skills, jd_skills).score
