"""Pydantic request/response schemas."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

# --------------------------------------------------------------------------- #
# /extract-skills
# --------------------------------------------------------------------------- #


class ExtractSkillsRequest(BaseModel):
    text: str = Field(
        ...,
        min_length=1,
        max_length=8000,
        description="Job description or CV text to extract skills from.",
        examples=["Yêu cầu 2 năm kinh nghiệm với Python, Docker và Kubernetes."],
    )
    normalize: bool = Field(
        True,
        description="Lower-case and canonicalise skill names (JavaScript, javascript, JS -> javascript).",
    )


class SkillSpan(BaseModel):
    skill: str
    start: int = Field(..., description="Character offset of the skill in the input text.")
    end: int = Field(..., description="Character offset just past the skill.")


class ExtractSkillsResponse(BaseModel):
    text: str = Field(..., description="Source text; spans use Python Unicode code-point offsets.")
    page_count: int | None = None
    warnings: list[str] = Field(default_factory=list)
    skills: list[str]
    spans: list[SkillSpan]
    count: int
    latency_ms: float
    model: str
    backend: str


# --------------------------------------------------------------------------- #
# /match
# --------------------------------------------------------------------------- #


class _SkillLists(BaseModel):
    """Shared validation: strip blanks and require a usable job description."""

    cv_skills: list[str] = Field(
        default_factory=list,
        max_length=500,
        description="Skills extracted from the candidate's CV.",
        examples=[["python", "fastapi", "postgresql"]],
    )
    jd_skills: list[str] = Field(
        ...,
        max_length=500,
        description="Skills extracted from the job description. Must not be empty.",
        examples=[["python", "fastapi", "postgresql", "docker", "kubernetes"]],
    )

    @field_validator("cv_skills", "jd_skills")
    @classmethod
    def _strip_skills(cls, values: list[str]) -> list[str]:
        return [value.strip() for value in values if value and value.strip()]

    @field_validator("jd_skills")
    @classmethod
    def _require_jd_skills(cls, values: list[str]) -> list[str]:
        if not values:
            raise ValueError("jd_skills must contain at least one skill")
        return values


class MatchRequest(_SkillLists):
    pass


class ScoreBreakdown(BaseModel):
    """The two components of the hybrid score, so the number is explainable."""

    tfidf_cosine: float = Field(..., ge=0, le=1, description="TF-IDF cosine similarity.")
    overlap_ratio: float = Field(
        ..., ge=0, le=1, description="Share of the job's skills the CV covers."
    )
    tfidf_weight: float = 0.6
    overlap_weight: float = 0.4
    formula: str = "0.6 * tfidf_cosine + 0.4 * overlap_ratio"


class MatchResponse(BaseModel):
    matched: list[str] = Field(..., description="Job skills the CV covers, in JD order.")
    missing: list[str] = Field(..., description="Job skills the CV lacks, in JD order.")
    extra: list[str] = Field(..., description="CV skills the job never asked for, in CV order.")
    score: float = Field(..., ge=0, le=1, description="Hybrid score.")
    score_breakdown: ScoreBreakdown
    matched_count: int
    missing_count: int
    extra_count: int


# --------------------------------------------------------------------------- #
# /interview-prep
# --------------------------------------------------------------------------- #


class InterviewPrepRequest(_SkillLists):
    num_questions: int = Field(
        5,
        ge=1,
        le=10,
        description="How many questions Gemini should write.",
    )


class InterviewQuestion(BaseModel):
    skill: str = Field(..., description="The skill the question tests.")
    question: str
    difficulty: Literal["basic", "intermediate", "advanced"]
    why: str = Field(..., description="What the question reveals about the candidate.")


class InterviewPrepResponse(BaseModel):
    questions: list[InterviewQuestion]
    missing_skills: list[str] = Field(
        ..., description="Gap that drove the questions; empty when the CV covers the JD."
    )
    focus_skills: list[str] = Field(
        ..., description="Skills Gemini was actually told to focus on."
    )
    model: str
    latency_ms: float


# --------------------------------------------------------------------------- #
# /health
# --------------------------------------------------------------------------- #


class HealthResponse(BaseModel):
    status: str
    model_loaded: bool
    backend: str
    model_dir: str
    version: str
    gemini_configured: bool
    ocr_enabled: bool = Field(..., description="OCR opt-in flag, not proof the engine/languages are installed.")
