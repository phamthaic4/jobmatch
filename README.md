# JobMatch

CV–JD skill gap analyzer. Paste a CV and a job description, the API extracts the IT skills from both with a **custom fine-tuned PhoBERT NER model**, compares them, and turns the gaps into interview questions with Gemini.

> **Status:** Week 7 checkpoint — `POST /extract-skills`, `POST /match` and `POST /interview-prep` working; ONNX inference at **12.2 ms** per sentence on CPU.

[![Python](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.141-009688.svg)](https://fastapi.tiangolo.com/)
[![PyTorch](https://img.shields.io/badge/PyTorch-2.x-orange.svg)](https://pytorch.org/)
[![ONNX](https://img.shields.io/badge/ONNX--Runtime-purple.svg)](https://onnxruntime.ai/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![CI](https://github.com/phamthaic4/jobmatch/actions/workflows/ci.yml/badge.svg)](https://github.com/phamthaic4/jobmatch/actions/workflows/ci.yml)

## The model is mine, not a hardcoded list

The skill extractor is the PhoBERT model trained in
[vietnamese-job-skill-ner](https://github.com/phamthaic4/vietnamese-job-skill-ner) —
350 hand-labelled Vietnamese job-description sentences, entity-level **test F1 0.6711**
(`seqeval`), with a full error analysis. This repo serves it over HTTP.

```
CV / JD text
     │
     ▼
POST /extract-skills ──► PhoBERT NER (ONNX, 12.2 ms/sentence)
     │
     ▼
{ skills, spans }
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
pip install -r requirements.txt

cp .env.example .env        # Windows: copy .env.example .env — then set GOOGLE_API_KEY for /interview-prep

uvicorn app.main:app --reload
```

The checkpoint (~513 MB) is downloaded automatically from the Proj 1 release on first start and verified by SHA-256. Then open <http://127.0.0.1:8000/docs> for the Swagger UI.

```bash
curl -X POST http://127.0.0.1:8000/extract-skills \
  -H "Content-Type: application/json" \
  -d '{"text": "Ứng tuyển Backend Developer. Yêu cầu 3 năm kinh nghiệm với Python, FastAPI, PostgreSQL, Docker và Kubernetes."}'
```

```json
{
  "skills": ["python", "fastapi", "postgresql", "docker", "kubernetes"],
  "spans": [{"skill": "python", "start": 59, "end": 65}, "..."],
  "count": 5,
  "latency_ms": 20.55,
  "model": "vinai/phobert-base (fine-tuned)",
  "backend": "onnx"
}
```

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Liveness probe + model status |
| `POST` | `/extract-skills` | Extract skills from a CV / job description |
| `POST` | `/match` | Compare CV skills vs JD skills → matched / missing / extra + hybrid score |
| `POST` | `/interview-prep` | Turn the skill gap into interview questions (Gemini; needs `GOOGLE_API_KEY`) |
| `GET` | `/docs` | Swagger UI |

`POST /extract-skills` takes `{"text": str, "normalize": bool}` and returns the skill list, the character spans of every skill in the source text, and the inference latency.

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

Every question comes back as `{skill, question, difficulty, why}` — `why` states what the question is meant to reveal. The model is constrained to JSON through `responseSchema`, so there is no prose to strip on the client, and thinking is disabled (`thinkingBudget = 0`) because question writing needs no reasoning budget.

## Inference backends

The same weights can be served two ways — `JOBMATCH_MODEL_BACKEND=onnx|transformers`.

| Backend | Short sentence | Full JD (62 tokens) | Notes |
|---|---|---|---|
| **ONNX Runtime** | **12.2 ms** | 37.3 ms | default — 2.5× faster than PyTorch on CPU |
| transformers (PyTorch) | 30.5 ms | 54.3 ms | easier to debug, higher memory |

Reproduce with `python scripts/benchmark.py`. The short-sentence numbers match Proj 1's published benchmark (ONNX 12.55 ms, PyTorch 35.39 ms), which confirms this service runs the same model in the same way.

## Skill normalisation

The model returns the casing used in the source text, so `ReactJS`, `reactjs` and `K8s` would look like three different skills. `app/services/normalizer.py` canonicalises them through a synonym map:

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
├── app/
│   ├── main.py              # FastAPI app, /health, CORS
│   ├── config.py            # env-driven settings
│   ├── schemas.py           # Pydantic v2 request/response models
│   ├── dependencies.py      # model singleton
│   ├── routers/
│   │   ├── skills.py        # /extract-skills
│   │   ├── match.py         # /match
│   │   └── interview.py     # /interview-prep
│   ├── prompts/interview.txt
│   └── services/
│       ├── ner_model.py     # checkpoint bootstrap + inference (ONNX / PyTorch)
│       ├── normalizer.py    # synonym map
│       ├── matcher.py       # skill gap + hybrid score (pure functions)
│       └── gemini.py        # Gemini REST client (httpx, no SDK)
├── models/phobert-ner/       # checkpoint (gitignored — auto-downloaded)
├── scripts/benchmark.py     # latency benchmark
├── tests/                   # 58 tests: normaliser, matcher, API end-to-end
└── .github/workflows/       # CI: lint + unit tests + API tests with weights
```

## Tests

```bash
python -m pytest              # everything (downloads the weights on first run)
python -m pytest -m "not slow"  # only the tests that need no weights
ruff check app scripts tests
```

CI runs all three: lint, unit tests, and the API tests with the real checkpoint pulled from the Proj 1 release.

58 tests: normaliser, matcher (pure functions, no weights), and API end-to-end. The Gemini route is exercised through `httpx.MockTransport`, so the suite passes with no API key and no network.

## Roadmap

- [x] **Week 6** — FastAPI skeleton, model integration, `POST /extract-skills`, `GET /health`
- [x] **Week 7** — `POST /match` (matched / missing / extra + hybrid score) and `POST /interview-prep` (Gemini)
- [ ] **Week 8** — Next.js 15 + TypeScript frontend: CV/JD panels, gap panel, interview panel
- [ ] **Week 9** — PDF upload, inline skill highlighting, Dockerfile + docker-compose
- [ ] **Week 10** — deploy (Railway API + Vercel web), public demo URL
- [ ] **Week 11** — `/rank` recruiter mode *(only if the demo is live)*
- [ ] **Week 12** — README, demo video, CV

## Related project

- **[vietnamese-job-skill-ner](https://github.com/phamthaic4/vietnamese-job-skill-ner)** — the model this API serves: dataset, training, ablations (PhoBERT vs XLM-R, LR sweep), OOV analysis and error breakdown.
