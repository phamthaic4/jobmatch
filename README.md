# JobMatch

CV–JD skill gap analyzer. Paste a CV or upload a PDF, review the extracted text, and add a job description. Optional OCR also reads JPG/PNG and scanned PDF pages. The API extracts IT skills with a **custom fine-tuned PhoBERT NER model**, compares them, and turns the gaps into interview questions with Gemini.

> **Status (2026-12-03, production preparation):** **225 backend tests passed on Windows** (4 OCR tests opt-in skipped; **226–229 passed** in offline Linux Docker with real OCR/NER). **42 mocked Chromium regressions passed** on dev and isolated production Docker; one synthetic document browser test against real API/OCR/model passed separately. API builds without local weights; dynamic `PORT`, `/ready`, exact-origin CORS, ASGI request guardrails, and an **OCI Always Free A1 + Caddy HTTPS** production Compose stack (`infra/docker-compose.prod.yml` + `infra/Caddyfile`) are ready. Public deployment is pending OCI VM provisioning; Gemini live checks remain from 2026-11-08. ONNX **12.2 ms** is a short-sentence benchmark, not PDF/OCR latency.

[![Python](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.141-009688.svg)](https://fastapi.tiangolo.com/)
[![PyTorch](https://img.shields.io/badge/PyTorch-2.x-orange.svg)](https://pytorch.org/)
[![ONNX](https://img.shields.io/badge/ONNX--Runtime-purple.svg)](https://onnxruntime.ai/)
[![Next.js](https://img.shields.io/badge/Next.js-15-black.svg)](https://nextjs.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![CI](https://github.com/phamthaic4/jobmatch/actions/workflows/ci.yml/badge.svg)](https://github.com/phamthaic4/jobmatch/actions/workflows/ci.yml)

## The model is mine, not a hardcoded list

The skill extractor is the PhoBERT model trained in
[vietnamese-job-skill-ner](https://github.com/phamthaic4/vietnamese-job-skill-ner) —
350 hand-labelled Vietnamese job-description sentences, entity-level **test F1 0.6711**
(`seqeval`), with a full error analysis. This repo serves it over HTTP.

```
CV PDF/image / CV or JD text  (frontend/ Analyzer, or curl)
     │
     ▼
POST /extract-skills ──► PhoBERT NER (ONNX, 12.2 ms/sentence)
     │
     ▼
{ text, skills, spans, page_count, warnings }
     │
     ├──► POST /match ──────────► { matched, missing, extra, score }
     │
     └──► POST /interview-prep ─► up to 10 questions from the gap (Gemini)
```

## Quick start

```bash
git clone https://github.com/phamthaic4/jobmatch.git
cd jobmatch

python -m venv .venv && source .venv/Scripts/activate   # Windows
pip install -r backend/requirements.txt

cp .env.example .env        # Windows: copy .env.example .env — then set GOOGLE_API_KEY for /interview-prep

cd backend
uvicorn app.main:app --reload
```

Then the frontend, in a second terminal:

```bash
cd frontend
npm ci
cp .env.local.example .env.local   # NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
npm run dev                        # http://127.0.0.1:3000
```

The checkpoint (~513 MB) is downloaded automatically from the Proj 1 release on first start and verified by SHA-256. OCR is disabled by default; see [Optional OCR](#optional-ocr) to enable image/scanned-PDF support. Then open <http://127.0.0.1:8000/docs> for the Swagger UI.

```bash
curl -X POST http://127.0.0.1:8000/extract-skills \
  -H "Content-Type: application/json" \
  -d '{"text": "Ứng tuyển Backend Developer. Yêu cầu 3 năm kinh nghiệm với Python, FastAPI, PostgreSQL, Docker và Kubernetes."}'
```

```json
{
  "text": "Ứng tuyển Backend Developer. Yêu cầu 3 năm kinh nghiệm với Python, FastAPI, PostgreSQL, Docker và Kubernetes.",
  "page_count": null,
  "warnings": [],
  "skills": ["python", "fastapi", "postgresql", "docker", "kubernetes"],
  "spans": [{"skill": "python", "start": 59, "end": 65}, "..."],
  "count": 5,
  "latency_ms": 20.55,
  "model": "vinai/phobert-base (fine-tuned)",
  "backend": "onnx"
}
```

## Docker (local)

Install Docker with a Linux engine and Compose. Run from the repository root;
no local model files are required for the build:

```bash
docker compose --env-file .env -f infra/docker-compose.yml up --build -d --wait
docker compose --env-file .env -f infra/docker-compose.yml ps
```

Open <http://127.0.0.1:3000> and <http://127.0.0.1:8000/docs>.
An independent build stage downloads pinned ONNX/tokenizer release assets, verifies
**both SHA-256 checksums**, and bakes only the six required files into the API image.
Run with `docker build -t jobmatch-api:local backend` from the repo root. Weights and
`.env` are excluded from the build context. Runtime model downloads are
disabled; both containers run as non-root users. `/ready` requires a loaded model,
not just a 200 liveness response. The first build is large and needs network access
for packages and weights; large downloads have timeouts/retries and use normal
Docker layer caching, without provider-specific cache mounts.

The explicit `--env-file .env` reads runtime settings from the root `.env` even though
the Compose file lives in `infra/`; no key is baked into
either image. Without it, extraction/matching still work and interview returns 503.
Only loopback ports are exposed. `NEXT_PUBLIC_API_URL` is a **build-time browser URL**:
use `http://127.0.0.1:8000` locally, not `http://api:8000`. A different URL requires
rebuilding the web image. Stop these services with `docker compose -f infra/docker-compose.yml stop`.

This is local packaging, not public deployment. For $0 public hosting on an OCI Always Free
A1 VM, see [`infra/docker-compose.prod.yml`](infra/docker-compose.prod.yml),
[`infra/Caddyfile`](infra/Caddyfile), and the [deployment runbook](docs/DEPLOYMENT.md). In
production, Caddy terminates automatic Let's Encrypt HTTPS and routes both API and web behind
one domain (`NEXT_PUBLIC_API_URL=/`, full **5 MiB** upload limit, empty `JOBMATCH_CORS_ORIGINS`),
while keeping internal ports unexposed.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Liveness probe + model status |
| `GET` | `/ready` | Readiness: HTTP 503 when model startup failed; use for hosting healthchecks |
| `POST` | `/extract-skills` | Extract skills from a CV / job description |
| `POST` | `/match` | Compare CV skills vs JD skills → matched / missing / extra + hybrid score |
| `POST` | `/interview-prep` | Turn the skill gap into interview questions (Gemini; needs `GOOGLE_API_KEY`) |
| `GET` | `/docs` | Swagger UI |

`POST /extract-skills` accepts either JSON `{"text": str, "normalize": bool}` or multipart `file` (PDF/JPG/JPEG/PNG) with optional `normalize`. It returns `text`, unique `skills`, every detected occurrence in `spans`, `page_count` (null for JSON, 1 for an image), `warnings`, and NER inference latency (not OCR/parsing time). Offsets are Unicode **code points** into the returned text, not JavaScript UTF-16 indexes. JSON text retains its original whitespace.

### Document upload

```bash
curl -X POST http://127.0.0.1:8000/extract-skills \
  -F "file=@cv.pdf;type=application/pdf" \
  -F "normalize=true"
```

- One `.pdf`, maximum **5 MiB / 20 pages / 8,000 extracted code points**; over-limit documents are rejected, not silently truncated. JSON also has an 8,000-code-point limit.
- Unsupported formats and mismatched image extension/MIME/signature return **415**; size/page/text/decoded-page-stream limits return **413**. Damaged, encrypted (including empty-password), empty and unreadable documents return **422**, with an actionable message. Images and scanned pages need explicitly enabled OCR; unavailable OCR never pretends it read the document.
- Pages with no readable text produce a warning if other pages are readable. This is not a guarantee of complete extraction: multi-column ordering, image-only sections within readable pages and unusual fonts need manual review.
- PDF parsing and image decoding/OCR run in a subprocess with a **15-second document deadline**, a 2 MiB decoded-PDF-page-stream limit and, on **Linux only**, a **512 MiB per-process address-space cap** (inherited by Tesseract). On timeout, the worker process tree is terminated. Decoding happens before the PDF stream-size check; Windows/macOS do not have the memory cap. Use Linux Docker for untrusted uploads; these bounds are not a complete sandbox or aggregate concurrency/rate limit.
- The API does not persist the original PDF; multipart temporary files are closed after processing. Successful analysis stores source text/spans in browser localStorage until **Xoá**.
- Long documents use overlapping PhoBERT windows with global source offsets instead of dropping everything after the first model window. Full-document latency is higher than the short-sentence benchmark.

### Optional OCR

Set `JOBMATCH_ENABLE_OCR=1` in the root `.env` and recreate the API with Compose (or restart a locally run Python API). Default **0** preserves text-only PDF parsing without Tesseract. OCR never sends the CV to Gemini or an external OCR service. `/health.ocr_enabled` and the header show the flag, not a verified engine/language check; the header identifies older APIs without this field. Model readiness alone does not prove OCR works.

- **Docker:** includes Tesseract and `vie`/`eng` language data; enable the flag, then run `docker compose --env-file .env -f infra/docker-compose.yml up --build -d --wait`. `build` alone does not update an already running container. To opt in for one local recreation without changing `.env`, set `$env:JOBMATCH_ENABLE_OCR = "1"` in PowerShell before the Compose command; it persists in that container but a later recreation must use the flag again.
- **Windows:** install with `winget install UB-Mannheim.TesseractOCR`, and install **both Vietnamese and English** language data. The standard `C:/Program Files/Tesseract-OCR/tesseract.exe` location is auto-detected; otherwise use `JOBMATCH_TESSERACT_CMD`. Check with `tesseract --list-langs` (or the executable's full path). If `vie` is missing, obtain `vie.traineddata` from the official [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) repository; `TESSDATA_PREFIX` can point to a user-owned directory containing **both** `vie.traineddata` and `eng.traineddata`. Do not assume the Windows installer includes Vietnamese.
- **Linux:** install `tesseract-ocr tesseract-ocr-vie tesseract-ocr-eng`; Python dependencies are in `backend/requirements.txt`.

Single-frame JPG/JPEG/PNG must be at most **5 MiB / 16 million pixels**, and the recognized text at most **8000 code points**. Animated PNG is rejected rather than silently reading only its first frame. EXIF orientation is applied and transparent pixels are composited on white. PDF pages without text are rendered at 200 DPI, with the same pixel limit checked before rendering. Each Tesseract call has an **8-second timeout**, still subject to the 15-second whole-document deadline: a 20-page scanned CV can be rejected for time even if under the page limit. BLAS/OpenMP thread limits apply only inside the parser/OCR worker to keep imports within its memory cap; NER inference settings are unchanged.

OCR warnings survive with the analyzed session; review/correct the text before matching. Mixed-content pages that already have readable text are **not** OCR'd for image-only sections. Multi-column ordering, unusual fonts, blur, handwriting and rotation not described by EXIF can still lose or alter content. Functional synthetic fixtures are not an OCR-accuracy benchmark on real CVs.

Real OCR tests are opt-in locally (requires the engine and both languages):

```powershell
cd backend
$env:JOBMATCH_TEST_OCR = "1"
python -m pytest -m ocr -q
```

### Match CV against JD

`POST /match` takes the two skill lists (whatever `/extract-skills` returned) and answers with the gap and a hybrid score:

```bash
curl -X POST http://127.0.0.1:8000/match \
  -H "Content-Type: application/json" \
  -d '{"cv_skills": ["Python","FastAPI","PostgreSQL","Docker","ReactJS","Git"],
       "jd_skills": ["Python","FastAPI","PostgreSQL","Docker","Kubernetes","K8s","CI/CD"]}'
```

```json
{
  "matched": ["python", "fastapi", "postgresql", "docker"],
  "missing": ["kubernetes", "ci/cd"],
  "extra": ["react", "git"],
  "score": 0.5685,
  "score_breakdown": {
    "tfidf_cosine": 0.5031,
    "overlap_ratio": 0.6667,
    "tfidf_weight": 0.6,
    "overlap_weight": 0.4,
    "formula": "0.6 * tfidf_cosine + 0.4 * overlap_ratio"
  },
  "matched_count": 4,
  "missing_count": 2,
  "extra_count": 2
}
```

`score = 0.6 × TF-IDF cosine + 0.4 × JD overlap`. The two halves fail in opposite directions, which is why both are there: overlap is pure recall of the job's requirements, while cosine punishes a CV padded with unrelated skills (every extra skill inflates the vector norm). `K8s` and `kubernetes` collapse into one skill because both lists are normalised before scoring. The scorer is a pure function over lists — no checkpoint needed, **~0.5 ms** per call.

### Interview prep

`POST /interview-prep` recomputes the gap and asks Gemini to write questions about it. It needs `GOOGLE_API_KEY`; without one the endpoint returns **503** rather than a confusing 500.

```bash
curl -X POST http://127.0.0.1:8000/interview-prep \
  -H "Content-Type: application/json" \
  -d '{"cv_skills": ["Python","FastAPI","Docker"],
       "jd_skills": ["Python","FastAPI","Docker","Kubernetes","CI/CD"],
       "num_questions": 5}'
```

Every question comes back as `{skill, question, difficulty, why}` — `why` states what the question is meant to reveal. The request uses `responseSchema` and disables thinking (`thinkingBudget = 0`). The server still validates the response envelope, completion status, nonblank fields, difficulty and requested count; incomplete or malformed upstream output returns **502**, not a partial success. Gemini writes questions from skill lists; it does not judge a candidate or calculate the match score.

## Web app (`frontend/`)

Next.js 15 (App Router) + TypeScript + Tailwind v4. Two routes, one shared session in `localStorage` — the interview page reuses exactly the skill list `/match` just scored, including anything you edited by hand.

| Route | What it does |
|---|---|
| `/` | Paste CV or drop/select PDF/JPG/PNG → review/edit text → analyze with JD. Source highlights, OCR warnings, request progress, editable skill chips, explainable score and gap panel. |
| `/interview` | `/interview-prep` with 1–10 questions, focused on the gap the server reported. |
| *(not implemented)* | `So sánh JD` is a disabled sidebar placeholder, not an available comparison feature. |

Document upload only prepares a preview: it does **not** compute a score. Review/edit the text, then click **Phân tích gap**. Unedited extraction is reused; editing the CV invalidates its cached spans. Editing the JD during upload does not cancel the CV preview. Highlights mark source mentions, not proven proficiency; manually added skills never acquire invented highlights. Progress labels follow actual requests, without simulated percentages.

**The chips are the fix for NER recall.** A skill written inside a project bullet sometimes survives tokenisation and sometimes does not, so a missing chip can be a false "missing". The CV chips are removable and you can type additions; every edit re-calls `/match`, so the browser never recomputes a gap itself. Hand-typed `K8s` or `SQL` normalises server-side, exactly like model output. Measured on the sample CV: `sql` missing → score `0.7952`; add the chip → `0.9002`, gap empty.

**The score is explained, not just displayed.** `Độ khớp` renders `score_breakdown` verbatim: the two bars are `overlap_ratio` and `tfidf_cosine`, and each matched skill shows its share of the `0.4` overlap weight (`0.4 / |JD|`). The `0.6` cosine term is a whole-list property, so it is deliberately *not* split per skill — the card says so instead of faking it.

Editing either text input immediately invalidates the previous score and saved interview session. Both skill lists remain editable even when extraction finds nothing; pending edits are serialized and late responses cannot restore a reset session. Returning from interview restores the last successful analysis. CV/JD text is stored in this browser's `localStorage`; use **Xoá** to clear it on a shared device.

The header distinguishes **Gemini configured** from a verified successful call. Requests have deadlines (health 5 s, extraction/match 60 s, interview 200 s). Missing-key errors explain the 503; failed regeneration clears old questions rather than presenting them as new. Gap analysis works without a Gemini key.

```bash
cd frontend
npm ci
npm run typecheck
npm run lint
npx playwright install chromium
npm run test:e2e
npm run build
```

Playwright starts a separate dev server on port 3100 and mocks API responses for repeatable success/error/race-condition tests. Do not run a local production build concurrently with a dev server sharing `.next`. The Docker build uses its own filesystem.

Dependency audit on 2026-11-29: **0 known vulnerabilities** (`npm audit`). Targeted overrides use PostCSS 8.5.32 inside Next and minimatch 11.0.5 inside typescript-estree; Next remains 15.5.29. This replaces the earlier, incorrect claim that fixing those advisories required Next 16. An audit result is not a guarantee that the application is vulnerability-free.

## Inference backends

The same weights can be served two ways — `JOBMATCH_MODEL_BACKEND=onnx|transformers`.

| Backend | Short sentence | Full JD (62 tokens) | Notes |
|---|---|---|---|
| **ONNX Runtime** | **12.2 ms** | 37.3 ms | default — 2.5× faster than PyTorch on CPU |
| transformers (PyTorch) | 30.5 ms | 54.3 ms | easier to debug, higher memory |

Reproduce with `python ../scripts/benchmark.py` from `backend/`. The short-sentence numbers match Proj 1's published benchmark (ONNX 12.55 ms, PyTorch 35.39 ms), which confirms this service runs the same model in the same way.

## Skill normalisation

The model returns the casing used in the source text, so `ReactJS`, `reactjs` and `K8s` would look like three different skills. `backend/app/services/normalizer.py` canonicalises them through a synonym map:

| In the text | Normalised |
|---|---|
| `ReactJS` | `react` |
| `NodeJS` | `node.js` |
| `K8s` | `kubernetes` |
| `Postgres` | `postgresql` |
| `Golang` | `go` |
| `RESTful API` | `rest api` |
| `C++` | `c/c++` |

Set `"normalize": false` to get the raw model output.

## Layout

```
jobmatch/
├── backend/
│   ├── app/
│   │   ├── main.py          # FastAPI app, /health, CORS
│   │   ├── config.py        # env-driven settings
│   │   ├── schemas.py       # Pydantic v2 request/response models
│   │   ├── routers/         # /extract-skills, /match, /interview-prep
│   │   ├── prompts/         # Gemini prompt templates
│   │   └── services/        # NER, PDF, matcher and Gemini clients
│   ├── tests/               # 226 checks, including 4 opt-in real OCR tests
│   ├── Dockerfile
│   ├── pyproject.toml
│   └── requirements.txt
├── models/phobert-ner/      # checkpoint (gitignored — auto-downloaded)
├── scripts/benchmark.py     # latency benchmark
├── frontend/                # Next.js 15 frontend (see "Web app")
│   └── src/{app,components,lib}/
├── infra/docker-compose.yml # local API + frontend stack
└── .github/workflows/       # CI: lint + unit tests + API tests with weights
```

## Tests

```bash
cd backend
python -m pytest              # everything (downloads the weights on first run)
python -m pytest -m "not slow"  # only the tests that need no weights
ruff check app ../scripts tests
```

CI is configured for four jobs: ruff, unit tests, frontend (ESLint + typecheck + production build + Playwright), and API tests with the real checkpoint and Tesseract/vie/eng. See the [workflow runs](https://github.com/phamthaic4/jobmatch/actions/workflows/ci.yml) for the current hosted result; passing local checks alone does not establish GitHub CI success.

**226 backend checks** cover normalisation, matching, API/document validation, overlapping NER windows, OCR, bounded token caching, verified model artifacts, production configuration/PORT/readiness, CORS, streamed body limits, rate/concurrency guards and failure/cancellation cleanup. On 2026-11-29, the new image passed **226 tests with `--network none` and a 2 GiB/2-CPU cap**, including real Tesseract/model tests; Windows passed **222 with 4 opt-in OCR tests skipped**. Gemini is mocked. 5 tests need the real model (one is also OCR), including detection at the end of a long PDF. Deterministic window cases exercise ONNX/Torch adapters with synthetic logits, not a new accuracy evaluation.

**41 mocked Playwright tests** passed on dev and isolated production web Docker on 2026-11-29: the existing Analyzer/document/session/mobile regressions plus busy/rate-limited interview errors that must not claim the API key is missing. An additional synthetic PNG browser test exercised the new running API/OCR/model, preview, match, navigation, warnings, reset and mobile (**42 passed** production). The separate CLI smoke verified two parallel text extractions, exact allowed/rejected CORS origins and synthetic PNG/JPEG/scanned-PDF OCR without Gemini. These are functional checks, not accuracy or worst-case load benchmarks.

**Earlier private-CV browser check (2026-11-29):** the previous recreated Compose stack processed a user-provided one-page image-only CV (~539 KiB). OCR returned HTTP 200 with **3131 code points and 62 detected mentions**; preview did not auto-match. A full-stack sample JD matched eight target skills; session navigation, warnings, reset and the 320 px viewport worked. The initial HTTP 422 was reproduced against a stale 09/11 API container without OCR before replacing it. This private-CV check was not rerun for production preparation; the CV is not in Git. OCR still misreads `HTML5` as `HTMLS`, and NER produces spurious skills on English text; functional checks do not establish accuracy/completeness.

To repeat the real-browser check with your own local document (no API mocks or Gemini calls):

```powershell
cd frontend
$env:PLAYWRIGHT_BASE_URL = "http://127.0.0.1:3000"
$env:JOBMATCH_SMOKE_DOCUMENT = "C:/path/to/cv.pdf"
npm run test:e2e -- --grep "real document"
```

`tests/document-live.spec.ts` is skipped unless that path is supplied and requires the current running API with OCR enabled. For a different test API URL set `PLAYWRIGHT_API_URL` to match the web bundle's `NEXT_PUBLIC_API_URL`. Screenshots/traces may contain CV text; keep outputs private. Current default dev result: **41 passed, 1 skipped**; isolated production with a generated synthetic document: **42 passed**. The earlier private-CV checkpoint was **40 passed**.

Separate real-browser checks through Compose on 2026-11-09 used a Vietnamese PDF: 173 code points preserved, repeated source mentions highlighted, no automatic matching on upload, score **0.5701 → 0.7809** after adding SQL. Scanned, encrypted and corrupt PDFs showed actionable errors; a partial empty-page warning survived navigation; editing/reset cleared stale results; the 320 px viewport had no page overflow or JavaScript page errors. This is a functional smoke test, not evaluation on a representative CV dataset. Earlier text/Gemini checks on 2026-11-08 returned sample score 0.7952 → 0.9002 and exactly 1/1 and 10/10 questions (2.03 s / 7.54 s).

## Roadmap

- [x] **Week 6** — FastAPI skeleton, model integration, `POST /extract-skills`, `GET /health`
- [x] **Week 7** — `POST /match` (matched / missing / extra + hybrid score) and `POST /interview-prep` (Gemini)
- [x] **Week 8** — Next.js 15 + TypeScript frontend: CV/JD panels, editable skill chips, gap panel, interview panel
- [x] **Week 9 · packaging** — API + web Dockerfiles, offline ONNX and local Compose verified
- [x] **Week 9 · PDF/UI** — bounded PDF upload + editable preview, Unicode source highlights, actual request progress, long-document windows; local Docker verified
- [x] **OCR extension** — opt-in JPG/PNG/scanned-page OCR, bounded worker, language/error handling and regression coverage; Windows/offline Linux Docker and real-browser scanned-CV smoke verified 2026-11-29
- [ ] **Week 10** — free public deploy (OCI Always Free A1 + Caddy HTTPS), public demo URL
- [ ] **Week 11** — `POST /infer-skills`: Gemini *proposes* skills the text only implies ("built an e-wallet" → payment security), each with the source sentence as evidence; the user approves them as chips before `/match` ever sees them. The LLM never writes to `matched` / `missing` / `score`. Then `/rank` recruiter mode *(only if the demo is live)*
- [ ] **Week 12** — README, demo video, CV

## Related project

- **[vietnamese-job-skill-ner](https://github.com/phamthaic4/vietnamese-job-skill-ner)** — the model this API serves: dataset, training, ablations (PhoBERT vs XLM-R, LR sweep), OOV analysis and error breakdown.
