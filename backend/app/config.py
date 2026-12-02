"""Runtime configuration — every value can be overridden by an env var."""

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

from .model_artifacts import RELEASE_BASE

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL_DIR = ROOT / "models" / "phobert-ner"

# .env is optional: on a deployed platform the values come from real env vars.
load_dotenv(ROOT / ".env")
LOCAL_ORIGINS = (
    "http://127.0.0.1:3000", "http://localhost:3000",
    "http://127.0.0.1:3100", "http://localhost:3100",
)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _positive_int(name: str, default: int, minimum: int = 1) -> int:
    value = int(os.getenv(name, default))
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}")
    return value


def _cors_origins(production: bool) -> tuple[str, ...]:
    raw = os.getenv("JOBMATCH_CORS_ORIGINS")
    if raw is None:
        return () if production else LOCAL_ORIGINS
    origins = tuple(dict.fromkeys(origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()))
    for origin in origins:
        parsed = urlsplit(origin)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.path or parsed.query or parsed.fragment or "*" in origin
                or any(character.isspace() for character in origin) or parsed.port == 0):
            raise ValueError("JOBMATCH_CORS_ORIGINS must contain exact http(s) origins, not wildcards/paths")
        if production and parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("Public production CORS origins must use HTTPS")
    return origins


@dataclass(frozen=True)
class Settings:
    app_name: str = "JobMatch API"
    version: str = "0.1.0"
    model_dir: Path = DEFAULT_MODEL_DIR
    # "onnx" (2.8x faster on CPU) or "transformers" (plain PyTorch)
    model_backend: str = "onnx"
    model_release_base: str = RELEASE_BASE
    # set to 0 in production images where the weights are baked in
    allow_model_download: bool = True
    max_text_length: int = 8000

    environment: str = "development"
    cors_origins: tuple[str, ...] = LOCAL_ORIGINS
    max_concurrent_requests: int = 2
    rate_limits_enabled: bool = False
    requests_per_minute: int = 120
    interview_requests_per_minute: int = 6
    body_timeout_seconds: int = 30

    # OCR is optional; text PDFs and JSON work without Tesseract.
    enable_ocr: bool = False
    tesseract_cmd: str = ""

    # Gemini (POST /interview-prep). Empty key = endpoint returns 503.
    google_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_timeout: float = 60.0

    @classmethod
    def from_env(cls) -> "Settings":
        model_dir = os.getenv("JOBMATCH_MODEL_DIR")
        environment = os.getenv("JOBMATCH_ENV", "development").strip().lower()
        if environment not in {"development", "test", "production"}:
            raise ValueError("JOBMATCH_ENV must be development, test or production")
        return cls(
            model_dir=Path(model_dir).resolve() if model_dir else DEFAULT_MODEL_DIR,
            model_backend=os.getenv("JOBMATCH_MODEL_BACKEND", cls.model_backend).lower(),
            allow_model_download=_env_bool("JOBMATCH_ALLOW_DOWNLOAD", cls.allow_model_download),
            max_text_length=int(os.getenv("JOBMATCH_MAX_TEXT_LENGTH", cls.max_text_length)),
            environment=environment,
            cors_origins=_cors_origins(environment == "production"),
            # Two slots preserve the frontend's parallel CV + JD extraction.
            max_concurrent_requests=_positive_int("JOBMATCH_MAX_CONCURRENT_REQUESTS", 2, minimum=2),
            rate_limits_enabled=environment == "production",
            requests_per_minute=_positive_int("JOBMATCH_REQUESTS_PER_MINUTE", 120),
            interview_requests_per_minute=_positive_int("JOBMATCH_INTERVIEW_REQUESTS_PER_MINUTE", 6),
            body_timeout_seconds=_positive_int("JOBMATCH_BODY_TIMEOUT_SECONDS", 30),
            enable_ocr=_env_bool("JOBMATCH_ENABLE_OCR", cls.enable_ocr),
            tesseract_cmd=os.getenv("JOBMATCH_TESSERACT_CMD", cls.tesseract_cmd).strip(),
            google_api_key=os.getenv("GOOGLE_API_KEY", cls.google_api_key).strip(),
            gemini_model=os.getenv("JOBMATCH_GEMINI_MODEL", cls.gemini_model),
            gemini_base_url=os.getenv(
                "JOBMATCH_GEMINI_BASE_URL", cls.gemini_base_url
            ).rstrip("/"),
            gemini_timeout=float(os.getenv("JOBMATCH_GEMINI_TIMEOUT", cls.gemini_timeout)),
        )


settings = Settings.from_env()
