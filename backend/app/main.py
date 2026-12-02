"""JobMatch API — CV / JD skill gap analyzer.

Backend for the JobMatch project: a fine-tuned PhoBERT NER model extracts IT
skills from a CV and a job description, the two skill sets are compared, and
Gemini turns the gaps into interview questions.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .dependencies import get_extractor
from .request_limits import RequestLimitsMiddleware
from .routers import interview, match, skills
from .schemas import HealthResponse

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("jobmatch")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Warm the model up at startup so the first request is not slow."""
    app.state.model_loaded = False
    app.state.model_backend = settings.model_backend
    try:
        extractor = get_extractor()
        app.state.model_loaded = True
        app.state.model_backend = extractor.backend
        logger.info(
            "model ready: backend=%s dir=%s", extractor.backend, extractor.model_dir
        )
    except Exception as exc:  # noqa: BLE001 - keep the API up and report the problem
        logger.warning("model not loaded at startup: %s", exc)
    yield
    app.state.model_loaded = False


app = FastAPI(
    title=settings.app_name,
    version=settings.version,
    description=(
        "Extract IT skills from Vietnamese job descriptions and CVs with a "
        "custom fine-tuned PhoBERT NER model."
    ),
    lifespan=lifespan,
)

app.add_middleware(RequestLimitsMiddleware, config=settings)
# CORS must wrap guardrail responses as well as successful route responses.
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

app.include_router(skills.router)
app.include_router(match.router)
app.include_router(interview.router)


@app.get("/health", response_model=HealthResponse, tags=["ops"])
def health() -> HealthResponse:
    """Report startup state; probes must not start duplicate model loads on failure."""
    loaded = getattr(app.state, "model_loaded", False)
    backend = getattr(app.state, "model_backend", settings.model_backend)

    return HealthResponse(
        status="ok" if loaded else "degraded",
        model_loaded=loaded,
        backend=backend,
        model_dir=str(settings.model_dir),
        version=settings.version,
        gemini_configured=bool(settings.google_api_key),
        ocr_enabled=settings.enable_ocr,
    )


@app.get("/ready", response_model=HealthResponse, tags=["ops"])
def readiness(response: Response) -> HealthResponse:
    """Readiness must not give the host a false HTTP 200 when model loading failed."""
    report = health()
    if not report.model_loaded:
        response.status_code = 503
    return report
