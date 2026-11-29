"""Gemini interview-question generation — one REST call, no SDK.

``google-generativeai`` is end-of-life (Google replaced it with
``google-genai``), and this service needs exactly one call, so it talks to the
REST API through httpx — already a dependency for the test client. That keeps
the Docker image small, avoids an SDK whose API surface keeps moving, and lets
the tests swap in ``httpx.MockTransport`` instead of hitting the network.

Two things are worth knowing about the request:

* ``thinkingBudget = 0`` — gemini-2.5-flash burns ~900 "thought" tokens by
  default, which took this call from 3.6 s to 8.5 s for a task that needs no
  reasoning budget.
* ``responseSchema`` — the model is forced to answer with the JSON shape the
  endpoint returns, so there is no prose to strip and no regex to maintain.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from ..config import settings

PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "interview.txt"

MAX_ATTEMPTS = 3
BACKOFF_SECONDS = 0.5
# Statuses worth retrying: overload, rate limit, gateway hiccup.
RETRY_STATUS = frozenset({429, 500, 502, 503, 504})

DIFFICULTIES = ("basic", "intermediate", "advanced")
_DIFFICULTY_ALIASES = {
    "easy": "basic",
    "basic": "basic",
    "medium": "intermediate",
    "moderate": "intermediate",
    "intermediate": "intermediate",
    "hard": "advanced",
    "advanced": "advanced",
    "expert": "advanced",
}

_SYSTEM_INSTRUCTION = (
    "You are a senior software engineer who has interviewed dozens of backend "
    "candidates. You write precise, situational technical questions and you "
    "never pad them with generic filler. You always answer in the language the "
    "task requests."
)

_RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "questions": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "skill": {"type": "STRING"},
                    "question": {"type": "STRING"},
                    "difficulty": {"type": "STRING", "enum": list(DIFFICULTIES)},
                    "why": {"type": "STRING"},
                },
                "required": ["skill", "question", "difficulty", "why"],
                "propertyOrdering": ["skill", "question", "difficulty", "why"],
            },
        }
    },
    "required": ["questions"],
}

# Test seam: tests set this to `httpx.MockTransport(handler)` so the whole
# route can run without a network or an API key.
_TRANSPORT: httpx.BaseTransport | None = None


class GeminiError(RuntimeError):
    """Gemini was called but did not produce usable questions."""


class GeminiNotConfiguredError(GeminiError):
    """`GOOGLE_API_KEY` is missing, so the endpoint cannot do its job."""


class _RetryableError(Exception):
    """Internal: a failure worth trying again (429, 5xx, timeout)."""


@dataclass(frozen=True)
class GeneratedQuestion:
    skill: str
    question: str
    difficulty: str
    why: str


@dataclass(frozen=True)
class InterviewQuestions:
    questions: list[GeneratedQuestion]
    model: str
    latency_ms: float
    attempts: int


def load_prompt() -> str:
    """Read the prompt template fresh, so editing it needs no restart."""
    return PROMPT_PATH.read_text(encoding="utf-8")


def build_prompt(
    cv_skills: list[str],
    jd_skills: list[str],
    missing_skills: list[str],
    num_questions: int,
    language: str = "Vietnamese",
) -> str:
    """Fill the prompt template.

    Questions target the gap; when the CV already covers the job description
    there is nothing missing, so the whole requirement list becomes the focus
    and the questions probe the claimed skills instead.
    """
    focus_skills = missing_skills or jd_skills
    focus_count = min(len(focus_skills), num_questions) or 1

    def render(skills: list[str]) -> str:
        return ", ".join(skills) if skills else "(none)"

    return load_prompt().format(
        cv_skills=render(cv_skills),
        jd_skills=render(jd_skills),
        missing_skills=render(missing_skills),
        focus_skills=render(focus_skills),
        focus_count=focus_count,
        num_questions=num_questions,
        language=language,
    )


def generate_interview_questions(
    cv_skills: list[str],
    jd_skills: list[str],
    missing_skills: list[str],
    num_questions: int = 5,
) -> InterviewQuestions:
    """Ask Gemini for interview questions about the gap.

    Raises:
        GeminiNotConfiguredError: no API key.
        GeminiError: the model answered, but not with usable questions.
    """
    api_key = settings.google_api_key.strip()
    if not api_key:
        raise GeminiNotConfiguredError(
            "GOOGLE_API_KEY is not set. Put a Gemini API key in .env "
            "(or in the platform's environment) to use /interview-prep."
        )

    payload = _build_payload(
        build_prompt(cv_skills, jd_skills, missing_skills, num_questions)
    )

    started = time.perf_counter()
    last_error = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            body = _post(payload, api_key)
        except _RetryableError as exc:
            last_error = str(exc)
            if attempt == MAX_ATTEMPTS:
                break
            time.sleep(BACKOFF_SECONDS * 2 ** (attempt - 1))
            continue

        questions = _parse_questions(body)
        if len(questions) != num_questions:
            raise GeminiError(f"Gemini returned {len(questions)} questions; expected {num_questions}")
        return InterviewQuestions(
            questions=questions,
            model=settings.gemini_model,
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
            attempts=attempt,
        )

    raise GeminiError(
        f"Gemini did not answer after {MAX_ATTEMPTS} attempts: {last_error}"
    )


def _build_payload(prompt: str) -> dict:
    return {
        "systemInstruction": {"parts": [{"text": _SYSTEM_INSTRUCTION}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.6,
            "maxOutputTokens": 2000,
            "responseMimeType": "application/json",
            "responseSchema": _RESPONSE_SCHEMA,
            "thinkingConfig": {"thinkingBudget": 0},
        },
    }


def _client() -> httpx.Client:
    """Retry without environment parsing when httpx rejects bracketed NO_PROXY IPv6."""
    try:
        return httpx.Client(timeout=settings.gemini_timeout, transport=_TRANSPORT)
    except httpx.InvalidURL:
        return httpx.Client(
            timeout=settings.gemini_timeout, transport=_TRANSPORT, trust_env=False
        )


def _post(payload: dict, api_key: str) -> dict:
    url = f"{settings.gemini_base_url}/models/{settings.gemini_model}:generateContent"

    try:
        with _client() as client:
            response = client.post(
                url,
                json=payload,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            )
    except httpx.TimeoutException as exc:
        raise _RetryableError(f"timeout after {settings.gemini_timeout:g}s") from exc
    except httpx.HTTPError as exc:
        raise GeminiError(f"cannot reach Gemini: {exc}") from exc

    if response.status_code in RETRY_STATUS:
        raise _RetryableError(f"HTTP {response.status_code}: {_error_detail(response)}")
    if response.status_code >= 400:
        raise GeminiError(f"HTTP {response.status_code}: {_error_detail(response)}")

    try:
        return response.json()
    except ValueError as exc:
        raise GeminiError("Gemini returned a non-JSON HTTP body") from exc


def _error_detail(response: httpx.Response) -> str:
    """Pull `error.message` out of Gemini's error envelope."""
    try:
        return str(response.json()["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return response.text[:300]


def _parse_questions(body: dict) -> list[GeneratedQuestion]:
    if not isinstance(body, dict):
        raise GeminiError("Gemini returned an invalid response object")
    candidates = body.get("candidates")
    if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
        raise GeminiError("Gemini returned no usable candidates")
    candidate = candidates[0]
    if candidate.get("finishReason") not in (None, "STOP"):
        raise GeminiError("Gemini did not finish generating questions")
    content = candidate.get("content")
    parts = content.get("parts") if isinstance(content, dict) else None
    if not isinstance(parts, list) or not all(
        isinstance(part, dict) and isinstance(part.get("text"), str) for part in parts
    ):
        raise GeminiError("Gemini returned invalid question content")
    text = "".join(part["text"] for part in parts).strip()
    if not text:
        raise GeminiError("Gemini returned no question text")

    try:
        parsed = json.loads(text)
    except ValueError as exc:
        raise GeminiError(f"Gemini did not return JSON: {text[:200]!r}") from exc

    raw_questions = parsed.get("questions") if isinstance(parsed, dict) else None
    if not isinstance(raw_questions, list) or not raw_questions:
        raise GeminiError("Gemini returned no questions")

    questions: list[GeneratedQuestion] = []
    for item in raw_questions:
        if not isinstance(item, dict) or not all(
            isinstance(item.get(key), str) and item[key].strip()
            for key in ("skill", "question", "difficulty", "why")
        ):
            raise GeminiError("Gemini returned an incomplete question")
        difficulty = _DIFFICULTY_ALIASES.get(item["difficulty"].strip().lower())
        if difficulty is None:
            raise GeminiError("Gemini returned an invalid difficulty")
        questions.append(
            GeneratedQuestion(
                skill=item["skill"].strip(),
                question=item["question"].strip(),
                difficulty=difficulty,
                why=item["why"].strip(),
            )
        )

    return questions
